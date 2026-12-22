import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get } from "../../api/client";
import { Button, ErrorNote, PageHead, SkeletonRows } from "../../ui";
import { HBars, Lines } from "../../ui/charts";
import { PriorityTag } from "./parts";

interface DeskReport {
  range: { from: string; to: string; days: number; timezone: string };
  totals: { created: number; resolved: number; created_before: number; resolved_before: number; open_now: number; breached_open: number };
  daily: { date: string; created: number; resolved: number }[];
  sla: {
    resolve: { met: number; missed: number; pct: number | null };
    response: { met: number; missed: number; pct: number | null; median_hours: number | null };
    by_priority: { priority: string; resolved: number; met: number; pct: number | null; median_hours: number | null; mean_hours: number | null }[];
    median_resolve_hours: number | null;
    mean_resolve_hours: number | null;
  };
  backlog: { group_id: number | null; group: string; p1: number; p2: number; p3: number; p4: number; total: number; older_than_week: number; unassigned: number; breached: number }[];
  ageing: { bucket: string; count: number }[];
  categories: { name: string; count: number }[];
  channels: { channel: string; count: number }[];
  agents: { id: number; name: string; resolved: number; median_hours: number | null }[];
}

const RANGES = [
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
  { days: 90, label: "90 days" },
];
const CHANNEL: Record<string, string> = { portal: "Portal", email: "Email", agent: "Logged by IT", api: "API" };

/** Hours as the shortest honest phrase: 40 min, 5.5 h, 3.2 days. */
export function duration(h: number | null | undefined): string {
  if (h === null || h === undefined) return "—";
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
  if (h < 48) return `${h < 10 ? h.toFixed(1) : Math.round(h)} h`;
  return `${(h / 24).toFixed(1)} days`;
}

function Delta({ now, before, goodWhenUp }: { now: number; before: number; goodWhenUp: boolean }) {
  if (!before && !now) return null;
  if (!before) return <div className="stat__note">none in the period before</div>;
  const pct = Math.round(((now - before) / before) * 100);
  if (pct === 0) return <div className="stat__note">same as the period before</div>;
  const up = pct > 0;
  const good = up === goodWhenUp;
  return (
    <div className="stat__note">
      <span className={good ? "delta delta--good" : "delta delta--bad"}>
        {up ? "▲" : "▼"} {Math.abs(pct)}%
      </span>{" "}
      on the period before
    </div>
  );
}

function shortDay(iso: string) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
function longDay(iso: string) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
}

export default function Reports() {
  const [days, setDays] = useState(30);
  const [asTable, setAsTable] = useState(false);
  const end = new Date();
  const start = new Date(end);
  start.setDate(end.getDate() - (days - 1));
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const q = useQuery({
    queryKey: ["desk-report", days],
    queryFn: () => get<DeskReport>("/reports/desk", { start: iso(start), end: iso(end) }),
  });
  const r = q.data;
  const pct = r?.sla.resolve.pct;
  return (
    <div className="page">
      <PageHead
        title="Desk reports"
        sub="How much came in, how fast it was handled, and what's still waiting."
        actions={
          <div className="segmented" role="group" aria-label="Period">
            {RANGES.map((x) => (
              <button key={x.days} type="button" className={days === x.days ? "is-on" : ""} aria-pressed={days === x.days} onClick={() => setDays(x.days)}>
                {x.label}
              </button>
            ))}
          </div>
        }
      />
      {q.error ? <ErrorNote error={q.error} /> : null}
      {!r ? (
        <SkeletonRows rows={6} cols={4} />
      ) : (
        <>
          <div className="stats">
            <div className="stat">
              <div className="stat__label">Tickets in</div>
              <div className="stat__value num">{r.totals.created}</div>
              <Delta now={r.totals.created} before={r.totals.created_before} goodWhenUp={false} />
            </div>
            <div className="stat">
              <div className="stat__label">Resolved</div>
              <div className="stat__value num">{r.totals.resolved}</div>
              <Delta now={r.totals.resolved} before={r.totals.resolved_before} goodWhenUp />
            </div>
            <div className="stat">
              <div className="stat__label">Resolved within target</div>
              <div className="stat__value num" style={{ color: pct !== null && pct !== undefined && pct < 80 ? "var(--amber)" : undefined }}>
                {pct === null || pct === undefined ? "—" : `${pct}%`}
              </div>
              <div className="stat__note">
                {r.sla.resolve.missed ? `${r.sla.resolve.missed} missed` : r.sla.resolve.met ? "none missed" : "nothing resolved yet"}
              </div>
            </div>
            <div className="stat">
              <div className="stat__label">Typical time to resolve</div>
              <div className="stat__value num">{duration(r.sla.median_resolve_hours)}</div>
              <div className="stat__note">median, first reply in {duration(r.sla.response.median_hours)}</div>
            </div>
            <Link to="/desk?view=open" className="stat">
              <div className="stat__label">Open now</div>
              <div className="stat__value num">{r.totals.open_now}</div>
              <div className="stat__note">{r.totals.breached_open ? `${r.totals.breached_open} past target` : "none past target"}</div>
            </Link>
          </div>

          <section className="panel">
            <div className="panel__head">
              <h2 style={{ flex: 1 }}>Coming in and going out</h2>
              <div className="legend" aria-hidden={asTable}>
                <span>
                  <i className="chart__swatch" style={{ background: "var(--chart-1)" }} /> Raised
                </span>
                <span>
                  <i className="chart__swatch" style={{ background: "var(--chart-2)" }} /> Resolved
                </span>
              </div>
              <Button size="sm" variant="ghost" onClick={() => setAsTable((v) => !v)}>
                {asTable ? "Show chart" : "Show as table"}
              </Button>
            </div>
            <div className="panel__body">
              {asTable ? (
                <div className="table-scroll">
                  <div className="table-wrap"><table className="table">
                    <thead>
                      <tr>
                        <th>Day</th>
                        <th className="t-right">Raised</th>
                        <th className="t-right">Resolved</th>
                      </tr>
                    </thead>
                    <tbody>
                      {r.daily.map((d) => (
                        <tr key={d.date}>
                          <td>{longDay(d.date)}</td>
                          <td className="t-right num">{d.created}</td>
                          <td className="t-right num">{d.resolved}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table></div>
                </div>
              ) : (
                <Lines
                  label={`Tickets raised and resolved per day over the last ${days} days`}
                  series={["Raised", "Resolved"]}
                  colors={["var(--chart-1)", "var(--chart-2)"]}
                  data={r.daily.map((d) => ({ label: shortDay(d.date), values: [d.created, d.resolved] }))}
                  tipTitle={(i) => longDay(r.daily[i].date)}
                />
              )}
            </div>
          </section>

          <div className="grid-2" style={{ marginTop: 16 }}>
            <section className="panel">
              <div className="panel__head">
                <h2>Targets by priority</h2>
              </div>
              <div className="table-wrap"><table className="table">
                <thead>
                  <tr>
                    <th>Priority</th>
                    <th className="t-right">Resolved</th>
                    <th>Within target</th>
                    <th className="t-right">Typical time</th>
                  </tr>
                </thead>
                <tbody>
                  {r.sla.by_priority.map((p) => (
                    <tr key={p.priority}>
                      <td>
                        <PriorityTag priority={p.priority} long />
                      </td>
                      <td className="t-right num">{p.resolved}</td>
                      <td>
                        {p.pct === null ? (
                          <span className="muted">—</span>
                        ) : (
                          <div className="usage">
                            <div className={`usage__bar ${p.pct < 80 ? "low" : ""}`}>
                              <span style={{ width: `${p.pct}%` }} />
                            </div>
                            <span className="usage__text num">{p.pct}%</span>
                          </div>
                        )}
                      </td>
                      <td className="t-right num">{duration(p.median_hours)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            </section>
            <section className="panel">
              <div className="panel__head">
                <h2>How long open tickets have waited</h2>
              </div>
              <div className="panel__body">
                {r.totals.open_now ? (
                  <HBars color="var(--chart-1)" format={(v) => String(v)} rows={r.ageing.map((a) => ({ label: a.bucket, value: a.count }))} />
                ) : (
                  <span className="muted">Nothing open. Enjoy it.</span>
                )}
              </div>
            </section>
          </div>

          <section className="panel" style={{ marginTop: 16 }}>
            <div className="panel__head">
              <h2>Backlog by group</h2>
            </div>
            {r.backlog.length ? (
              <div className="table-scroll">
                <div className="table-wrap"><table className="table">
                  <thead>
                    <tr>
                      <th>Group</th>
                      <th className="t-right">P1</th>
                      <th className="t-right">P2</th>
                      <th className="t-right">P3</th>
                      <th className="t-right">P4</th>
                      <th className="t-right">Open</th>
                      <th className="t-right">Nobody on it</th>
                      <th className="t-right">Over a week old</th>
                      <th className="t-right">Past target</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r.backlog.map((b) => (
                      <tr key={b.group}>
                        <td className="strong">{b.group}</td>
                        {(["p1", "p2", "p3", "p4"] as const).map((k) => (
                          <td key={k} className={`t-right num ${b[k] ? "" : "muted"}`}>
                            {b[k] || "·"}
                          </td>
                        ))}
                        <td className="t-right num strong">{b.total}</td>
                        <td className={`t-right num ${b.unassigned ? "" : "muted"}`}>{b.unassigned || "·"}</td>
                        <td className={`t-right num ${b.older_than_week ? "" : "muted"}`}>{b.older_than_week || "·"}</td>
                        <td className={`t-right num ${b.breached ? "text-red" : "muted"}`}>{b.breached || "·"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              </div>
            ) : (
              <div className="panel__body muted">No open tickets.</div>
            )}
          </section>

          <div className="grid-3" style={{ marginTop: 16 }}>
            <section className="panel">
              <div className="panel__head">
                <h2>What people asked about</h2>
              </div>
              <div className="panel__body">
                {r.categories.length ? (
                  <HBars color="var(--chart-1)" format={(v) => String(v)} rows={r.categories.map((c) => ({ label: c.name, value: c.count }))} />
                ) : (
                  <span className="muted">No tickets in this period.</span>
                )}
              </div>
            </section>
            <section className="panel">
              <div className="panel__head">
                <h2>How they came in</h2>
              </div>
              <div className="panel__body">
                {r.channels.length ? (
                  <HBars color="var(--chart-1)" format={(v) => String(v)} rows={r.channels.map((c) => ({ label: CHANNEL[c.channel] ?? c.channel, value: c.count }))} />
                ) : (
                  <span className="muted">No tickets in this period.</span>
                )}
              </div>
            </section>
            <section className="panel">
              <div className="panel__head">
                <h2>Resolved by</h2>
              </div>
              {r.agents.length ? (
                <div className="table-wrap"><table className="table">
                  <thead>
                    <tr>
                      <th>Person</th>
                      <th className="t-right">Resolved</th>
                      <th className="t-right">Typical time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r.agents.map((a) => (
                      <tr key={a.id}>
                        <td>{a.name}</td>
                        <td className="t-right num">{a.resolved}</td>
                        <td className="t-right num">{duration(a.median_hours)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              ) : (
                <div className="panel__body muted">Nothing resolved in this period.</div>
              )}
            </section>
          </div>
          <p className="muted" style={{ marginTop: 12, fontSize: "var(--text-sm)" }}>
            Days run midnight to midnight in {r.range.timezone}. Times are wall-clock from when a ticket was raised. Merged duplicates are left out.
          </p>
        </>
      )}
    </div>
  );
}
