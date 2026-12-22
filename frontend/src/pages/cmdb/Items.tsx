import { DownloadSimple, MagnifyingGlass, Plus, Stack, UploadSimple } from "@phosphor-icons/react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { get, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { date } from "../../lib/format";
import { CRITICALITY, daysUntil, HARDWARE, SERVICES, STATUS, TYPE_LABEL, TYPE_PLURAL } from "../../lib/labels";
import { Avatar, Badge, Button, Empty, ErrorNote, Input, PageHead, Select, SkeletonRows, Tip } from "../../ui";
import { useDebounced } from "../../ui/pickers";
import { ItemForm } from "./ItemForm";

type CI = Schemas["CIOut"];

export function DueDate({ iso, warnDays = 90 }: { iso: string | null | undefined; warnDays?: number }) {
  const d = daysUntil(iso);
  if (d === null) return <span className="faint">—</span>;
  const cls = d < 0 ? "due due--past" : d <= warnDays ? "due due--soon" : "due";
  const tip = d < 0 ? `${-d} days ago` : d === 0 ? "Today" : `In ${d} days`;
  return (
    <Tip label={tip}>
      <span className={cls}>{date(iso)}</span>
    </Tip>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const s = STATUS[status] ?? { label: status, tone: "neutral" as const };
  return (
    <Badge tone={s.tone} dot>
      {s.label}
    </Badge>
  );
}

export default function Items({ kind }: { kind: "hardware" | "service" }) {
  const nav = useNavigate();
  const { can } = useSession();
  const [params, setParams] = useSearchParams();
  const type = params.get("type") ?? "";
  const status = params.get("status") ?? "";
  const [q, setQ] = useState(params.get("q") ?? "");
  const dq = useDebounced(q, 250);
  const [cursor, setCursor] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const types = kind === "hardware" ? HARDWARE : SERVICES;
  const filters = { q: dq, kind, ci_type: type, status: status === "retired" ? "retired,disposed" : status, include_retired: status === "retired" };
  const list = useQuery({
    queryKey: ["items", filters, cursor],
    queryFn: () => get<Page<CI>>("/items", { ...filters, cursor, limit: 50, sort: kind === "hardware" ? "tag" : "name" }),
    placeholderData: keepPreviousData,
  });
  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
    setCursor(null);
  };
  const exportHref = `/api/v1/exports/items.csv?kind=${kind}${type ? `&ci_type=${type}` : ""}`;
  return (
    <div className="page">
      <PageHead
        title={kind === "hardware" ? "Devices" : "Services and applications"}
        sub={
          kind === "hardware"
            ? "Laptops, servers, network gear and everything else with a serial number."
            : "What the business runs on, who owns it and what it depends on."
        }
        actions={
          <>
            <Button variant="ghost" onClick={() => (window.location.href = exportHref)}>
              <DownloadSimple size={15} /> Export
            </Button>
            {can("agent") && kind === "hardware" ? (
              <Link to="/devices/import" className="btn btn--ghost">
                <UploadSimple size={15} /> Import
              </Link>
            ) : null}
            {can("agent") ? (
              <Button variant="primary" onClick={() => setAdding(true)}>
                <Plus size={15} weight="bold" /> {kind === "hardware" ? "Add device" : "Add service"}
              </Button>
            ) : null}
          </>
        }
      />
      <div className="chips" role="tablist" aria-label="Type">
        <button className={`chip ${type === "" ? "is-on" : ""}`} onClick={() => setParam("type", "")}>
          All
        </button>
        {types.map((t) => (
          <button key={t} className={`chip ${type === t ? "is-on" : ""}`} onClick={() => setParam("type", t)}>
            {TYPE_PLURAL[t]}
          </button>
        ))}
      </div>
      <section className="panel">
        <div className="toolbar">
          <div className="search">
            <MagnifyingGlass size={15} />
            <Input
              placeholder={kind === "hardware" ? "Tag, serial, model, person" : "Name or host"}
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setCursor(null);
              }}
              aria-label="Search"
            />
          </div>
          <Select style={{ width: 160, height: 30 }} value={status} onChange={(e) => setParam("status", e.target.value)} aria-label="Status">
            <option value="">Active</option>
            {(kind === "hardware" ? ["in_stock", "in_use", "in_repair", "planned"] : ["in_use", "planned"]).map((s) => (
              <option key={s} value={s}>
                {STATUS[s].label}
              </option>
            ))}
            <option value="retired">Retired or disposed</option>
          </Select>
          <div className="spacer" />
          <span className="muted num">{list.data ? `${list.data.total.toLocaleString()} items` : ""}</span>
        </div>
        {list.error ? <ErrorNote error={list.error} /> : null}
        <div className="table-wrap">
          <table className="table">
            <thead>
              {kind === "hardware" ? (
                <tr>
                  <th>Tag</th>
                  <th>Device</th>
                  <th>Status</th>
                  <th>With</th>
                  <th>Warranty</th>
                  <th>Refresh</th>
                </tr>
              ) : (
                <tr>
                  <th>Name</th>
                  <th>Type</th>
                  <th>Criticality</th>
                  <th>Owner</th>
                  <th>Status</th>
                </tr>
              )}
            </thead>
            {list.isLoading ? (
              <SkeletonRows cols={kind === "hardware" ? 6 : 5} />
            ) : (
              <tbody>
                {list.data?.items.map((ci) =>
                  kind === "hardware" ? (
                    <tr key={ci.id} className="is-link" onClick={() => nav(`/items/${ci.id}`)}>
                      <td className="t-shrink">
                        <span className="tag">{ci.tag ?? "—"}</span>
                      </td>
                      <td>
                        <Link to={`/items/${ci.id}`} style={{ fontWeight: 500 }} onClick={(e) => e.stopPropagation()}>
                          {ci.name}
                        </Link>
                        <div className="muted" style={{ fontSize: "var(--text-sm)" }}>
                          {TYPE_LABEL[ci.ci_type]}
                          {ci.serial ? ` · ${ci.serial}` : ""}
                        </div>
                      </td>
                      <td>
                        <StatusBadge status={ci.status} />
                      </td>
                      <td>
                        {ci.owner ? (
                          <span className="row">
                            <Avatar name={ci.owner.name} size="sm" />
                            {ci.owner.name}
                          </span>
                        ) : ci.location ? (
                          <span className="muted">{ci.location.name}</span>
                        ) : (
                          <span className="faint">—</span>
                        )}
                      </td>
                      <td className="num">
                        <DueDate iso={ci.warranty_end} />
                      </td>
                      <td className="num">
                        <DueDate iso={ci.refresh_due} />
                      </td>
                    </tr>
                  ) : (
                    <tr key={ci.id} className="is-link" onClick={() => nav(`/items/${ci.id}`)}>
                      <td style={{ fontWeight: 500 }}>
                        {ci.name}
                        {ci.hostname ? (
                          <div className="muted mono" style={{ fontSize: "var(--text-sm)", fontWeight: 400 }}>
                            {ci.hostname}
                          </div>
                        ) : null}
                      </td>
                      <td className="muted">{TYPE_LABEL[ci.ci_type]}</td>
                      <td>{ci.criticality ? <Badge tone={CRITICALITY[ci.criticality].tone}>{CRITICALITY[ci.criticality].label}</Badge> : null}</td>
                      <td>{ci.owner ? <span className="row"><Avatar name={ci.owner.name} size="sm" />{ci.owner.name}</span> : <span className="faint">—</span>}</td>
                      <td>
                        <StatusBadge status={ci.status} />
                      </td>
                    </tr>
                  ),
                )}
              </tbody>
            )}
          </table>
        </div>
        {list.data && list.data.items.length === 0 ? (
          <Empty
            icon={<Stack size={28} />}
            title={dq || type || status ? "Nothing matches" : kind === "hardware" ? "No devices yet" : "No services yet"}
            action={
              !dq && !type && !status && can("agent") ? (
                <div className="row">
                  {kind === "hardware" ? (
                    <Link className="btn" to="/devices/import">
                      Import a CSV
                    </Link>
                  ) : null}
                  <Button variant="primary" onClick={() => setAdding(true)}>
                    {kind === "hardware" ? "Add a device" : "Add a service"}
                  </Button>
                </div>
              ) : null
            }
          >
            {dq || type || status
              ? "Try another search or clear the filters."
              : kind === "hardware"
                ? "Add devices one by one, or import a spreadsheet or a Snipe-IT export."
                : "Start with the services people would notice if they stopped: email, ERP, payroll, Wi-Fi."}
          </Empty>
        ) : null}
        {list.data?.next_cursor || cursor ? (
          <div className="panel__foot">
            <Button size="sm" disabled={!cursor} onClick={() => setCursor(null)}>
              First page
            </Button>
            <Button size="sm" disabled={!list.data?.next_cursor} onClick={() => setCursor(list.data?.next_cursor ?? null)}>
              Next page
            </Button>
          </div>
        ) : null}
      </section>
      {adding ? <ItemForm item={null} kind={kind} onClose={() => setAdding(false)} /> : null}
    </div>
  );
}
