import { CaretDown, CaretRight, MagnifyingGlass, Package, Warning } from "@phosphor-icons/react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { Link } from "react-router";
import { get, type Page, type Schemas } from "../../api/client";
import { ago } from "../../lib/format";
import { Badge, Empty, ErrorNote, Input, PageHead, SkeletonRows } from "../../ui";
import { useDebounced } from "../../ui/pickers";

type Row = Schemas["SoftwareRow"];
type Comp = Schemas["ComplianceRow"];

function Devices({ name }: { name: string }) {
  const q = useQuery({ queryKey: ["software", "devices", name], queryFn: () => get<Schemas["InstallOut"][]>("/software/devices", { name }) });
  if (!q.data) return <div className="skeleton" style={{ height: 14, width: 200 }} />;
  return (
    <div className="sw-devices">
      {q.data.map((d) => (
        <Link key={`${d.ci.id}-${d.version}`} to={`/items/${d.ci.id}?tab=software`} className="sw-device">
          <span>{d.ci.name}</span>
          <span className="mono faint">{d.version || "no version"}</span>
          <span className="faint">since {ago(d.first_seen_at)}</span>
        </Link>
      ))}
    </div>
  );
}

function Compliance() {
  const q = useQuery({ queryKey: ["compliance"], queryFn: () => get<Comp[]>("/reports/compliance") });
  if (!q.data?.length) return null;
  const issues = q.data.filter((c) => c.state === "over" || c.state === "unlicensed");
  return (
    <section className="panel" style={{ marginBottom: 16 }}>
      <div className="panel__head">
        <h2>Licence check</h2>
        <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
          Installs the agent found, against the seats you pay for.
        </span>
        <div className="spacer" />
        {issues.length ? (
          <Badge tone="red" dot>
            {issues.length} to look at
          </Badge>
        ) : (
          <Badge tone="green" dot>
            All covered
          </Badge>
        )}
      </div>
      <div className="comp-grid">
        {q.data.map((c) => {
          const pct = c.seats ? Math.min(100, (c.installed_on / Math.max(c.seats, 1)) * 100) : c.installed_on ? 100 : 0;
          return (
            <div key={c.product_id} className={`comp comp--${c.state}`}>
              <div className="comp__name">
                {c.product.toLowerCase().startsWith(c.publisher.toLowerCase()) ? null : <span className="faint">{c.publisher} </span>}
                {c.product}
              </div>
              <div className="comp__nums">
                <span className="num comp__big">{c.installed_on}</span>
                <span className="muted">
                  installed{c.seats === null ? (c.licences ? ", site licence" : "") : ` of ${c.seats} seats`}
                </span>
              </div>
              <div className="comp__bar" aria-hidden>
                <span style={{ width: `${pct}%` }} />
              </div>
              <div className="comp__note">
                {c.state === "over" ? (
                  <>
                    <Warning size={13} weight="fill" /> {c.gap} more install{c.gap === 1 ? "" : "s"} than seats
                  </>
                ) : c.state === "unlicensed" ? (
                  <>
                    <Warning size={13} weight="fill" /> Installed with no licence on file
                  </>
                ) : c.state === "spare" ? (
                  <>{c.gap} seats not installed anywhere</>
                ) : (
                  <>Covered</>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default function Software() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 250);
  const [open, setOpen] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["software", dq], queryFn: () => get<Page<Row>>("/software", { q: dq, limit: 200 }), placeholderData: keepPreviousData });
  return (
    <div className="page">
      <PageHead title="Software" sub="Everything the agent found installed, across every computer that reports." />
      <Compliance />
      <section className="panel">
        <div className="toolbar">
          <div className="search">
            <MagnifyingGlass size={15} />
            <Input placeholder="App or publisher" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search software" />
          </div>
          <div className="spacer" />
          <span className="muted num">{list.data ? `${list.data.total.toLocaleString()} apps` : ""}</span>
        </div>
        {list.error ? <ErrorNote error={list.error} /> : null}
        {list.data && !list.data.items.length ? (
          <Empty icon={<Package size={22} />} title={dq ? "Nothing matches that" : "No software yet"}>
            {dq ? "Try part of the name." : <>Install the agent on a few computers from <Link to="/agents">Agents</Link>.</>}
          </Empty>
        ) : (
          <div className="table-wrap"><table className="table">
            <thead>
              <tr>
                <th>App</th>
                <th>Publisher</th>
                <th>Licence</th>
                <th style={{ textAlign: "right" }}>Computers</th>
              </tr>
            </thead>
            {list.isLoading ? (
              <SkeletonRows cols={4} />
            ) : (
              <tbody>
                {list.data?.items.map((s) => (
                  <Fragment key={s.name}>
                    <tr className="is-link" onClick={() => setOpen(open === s.name ? null : s.name)} aria-expanded={open === s.name}>
                      <td style={{ fontWeight: 500 }}>
                        {open === s.name ? <CaretDown size={12} className="faint" /> : <CaretRight size={12} className="faint" />} {s.name}
                        {s.versions > 1 ? <span className="faint" style={{ fontWeight: 400 }}> · {s.versions} versions</span> : null}
                      </td>
                      <td className="muted">{s.publisher ?? ""}</td>
                      <td>{s.product ? <Badge tone="accent">{s.product}</Badge> : <span className="faint">—</span>}</td>
                      <td className="num" style={{ textAlign: "right" }}>
                        {s.devices}
                      </td>
                    </tr>
                    {open === s.name ? (
                      <tr className="sw-expand">
                        <td colSpan={4}>
                          <Devices name={s.name} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                ))}
              </tbody>
            )}
          </table></div>
        )}
      </section>
    </div>
  );
}
