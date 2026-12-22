import { ClockCounterClockwise } from "@phosphor-icons/react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { get, type Page, type Schemas } from "../../api/client";
import { ago, date, dateTime } from "../../lib/format";
import { Avatar, Badge, Button, Empty, ErrorNote, PageHead, Select, SkeletonRows, Tip } from "../../ui";

type Entry = Schemas["AuditOut"];

const ENTITIES = ["user", "group", "department", "settings", "api_key", "system"];

/** Dates come back as ISO text and choices as code words. Both read better as plain words. */
function plain(v: unknown): string {
  const s = String(v);
  if (/^\d{4}-\d\d-\d\dT/.test(s)) return dateTime(s);
  if (/^\d{4}-\d\d-\d\d$/.test(s)) return date(s);
  return /^[a-z]+(_[a-z]+)+$/.test(s) ? s.replace(/_/g, " ") : s;
}

function Value({ v, names }: { v: unknown; names?: Record<string, string> }) {
  if (v === null || v === undefined || v === "") return <span className="faint">empty</span>;
  if (Array.isArray(v)) return <span>{v.length ? v.join(", ") : <span className="faint">none</span>}</span>;
  if (typeof v === "object") return <span className="mono">{JSON.stringify(v)}</span>;
  if (typeof v === "boolean") return <span>{v ? "yes" : "no"}</span>;
  return <span>{names?.[String(v)] ?? plain(v)}</span>;
}

export function ChangeList({ entry }: { entry: Entry }) {
  const keys = Array.from(new Set([...Object.keys(entry.before ?? {}), ...Object.keys(entry.after ?? {})]));
  if (!keys.length || entry.action === "create") return null;
  return (
    <dl className="changes">
      {keys.map((k) => (
        <div key={k} className="changes__row">
          <dt>{k.replace(/_id$/, "").replace(/^ci$/, "item").replace(/_/g, " ")}</dt>
          <dd>
            <span className="changes__old">
              <Value v={entry.before?.[k]} names={entry.names?.[k]} />
            </span>
            <span className="changes__arrow">→</span>
            <Value v={entry.after?.[k]} names={entry.names?.[k]} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

export default function Audit() {
  const [entity, setEntity] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["audit", entity, cursor],
    queryFn: () => get<Page<Entry>>("/audit", { entity, cursor, limit: 50 }),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="page">
      <PageHead title="Audit log" sub="Every change anyone makes, with the values before and after. Entries can't be edited or deleted." />
      <section className="panel">
        <div className="toolbar">
          <Select style={{ width: 180, height: 30 }} value={entity} onChange={(e) => { setEntity(e.target.value); setCursor(null); }} aria-label="Record type">
            <option value="">All records</option>
            {ENTITIES.map((e) => (
              <option key={e} value={e}>
                {e.replace("_", " ")}
              </option>
            ))}
          </Select>
          <div className="spacer" />
          <span className="muted num">{list.data ? `${list.data.total} entries` : ""}</span>
        </div>
        {list.error ? <ErrorNote error={list.error} /> : null}
        <div className="table-wrap"><table className="table">
          <thead>
            <tr>
              <th style={{ width: 160 }}>When</th>
              <th style={{ width: 200 }}>Who</th>
              <th>What changed</th>
            </tr>
          </thead>
          {list.isLoading ? (
            <SkeletonRows cols={3} />
          ) : (
            <tbody>
              {list.data?.items.map((e) => (
                <tr key={e.id} style={{ verticalAlign: "top" }}>
                  <td className="muted num">
                    <Tip label={dateTime(e.at)}>
                      <span>{ago(e.at)}</span>
                    </Tip>
                  </td>
                  <td>
                    {e.actor ? (
                      <div className="row">
                        <Avatar name={e.actor.name} size="sm" />
                        {e.actor.name}
                      </div>
                    ) : (
                      <Badge>{e.actor_type}</Badge>
                    )}
                  </td>
                  <td>
                    <div>{e.summary}</div>
                    <ChangeList entry={e} />
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table></div>
        {list.data?.items.length === 0 ? <Empty icon={<ClockCounterClockwise size={28} />} title="Nothing recorded yet" /> : null}
        {list.data?.next_cursor || cursor ? (
          <div className="panel__foot">
            <Button size="sm" disabled={!cursor} onClick={() => setCursor(null)}>
              Newest
            </Button>
            <Button size="sm" disabled={!list.data?.next_cursor} onClick={() => setCursor(list.data?.next_cursor ?? null)}>
              Older
            </Button>
          </div>
        ) : null}
      </section>
    </div>
  );
}
