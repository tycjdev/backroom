import { Database, Desktop, HardDrives, Laptop, Printer, Stack, TreeStructure, WifiHigh, type Icon } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { get, type Schemas } from "../../api/client";
import { TYPE_LABEL } from "../../lib/labels";
import { CHANGE_STATUS, windowText } from "../../lib/itil";
import { Badge, Empty, ErrorNote } from "../../ui";
import { PriorityTag, TicketStatus } from "../desk/parts";

type Impact = Schemas["ItemImpact"];
type Node = Schemas["ImpactNode"];

const ICON: Record<string, Icon> = {
  laptop: Laptop,
  desktop: Desktop,
  server: HardDrives,
  virtual_machine: Stack,
  network: WifiHigh,
  printer: Printer,
  database: Database,
  application: TreeStructure,
  business_service: TreeStructure,
};

const W = 184;
const H = 54;
const GX = 48;
const GY = 14;
const PAD = 8;

export function ImpactGraph({ data, rootId }: { data: Impact; rootId: number }) {
  const nav = useNavigate();
  const layout = useMemo(() => {
    // Longest-path layering, so an item sits one column past everything it connects through.
    const depth = new Map<number, number>(data.nodes.map((n) => [n.id, n.depth]));
    for (let i = 0; i < data.nodes.length; i++) {
      let moved = false;
      for (const e of data.edges) {
        const s = depth.get(e.source);
        const t = depth.get(e.target);
        if (s === undefined || t === undefined) continue;
        if (s > 0 && t >= 0 && s < t + 1) {
          depth.set(e.source, Math.min(t + 1, 8));
          moved = true;
        }
        if (t < 0 && s <= 0 && t > s - 1) {
          depth.set(e.target, Math.max(s - 1, -8));
          moved = true;
        }
      }
      if (!moved) break;
    }
    depth.set(rootId, 0);
    const cols = new Map<number, Node[]>();
    for (const n of data.nodes) {
      const d = depth.get(n.id)!;
      cols.set(d, [...(cols.get(d) ?? []), n]);
    }
    const depths = [...cols.keys()].sort((a, b) => a - b);
    // order each column by where its neighbours sit in the column nearer the root, to cut crossings
    const index = new Map<number, number>([[rootId, 0]]);
    const neighbours = (id: number) => data.edges.flatMap((e) => (e.source === id ? [e.target] : e.target === id ? [e.source] : []));
    const outward = [...depths.filter((d) => d > 0), ...depths.filter((d) => d < 0).reverse()];
    for (const d of outward) {
      const col = cols.get(d)!;
      const near = d > 0 ? d - 1 : d + 1;
      const score = (n: Node) => {
        const ys = neighbours(n.id).filter((m) => depth.get(m) === near && index.has(m)).map((m) => index.get(m)!);
        return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 999;
      };
      col.sort((a, b) => score(a) - score(b) || a.name.localeCompare(b.name));
      col.forEach((n, i) => index.set(n.id, i - (col.length - 1) / 2));
    }
    const tallest = Math.max(...[...cols.values()].map((c) => c.length));
    const height = tallest * H + (tallest - 1) * GY + PAD * 2;
    const pos = new Map<number, { x: number; y: number }>();
    depths.forEach((d, ci) => {
      const col = cols.get(d)!;
      const colH = col.length * H + (col.length - 1) * GY;
      const top = (height - colH) / 2;
      col.forEach((n, ri) => pos.set(n.id, { x: PAD + ci * (W + GX), y: top + ri * (H + GY) }));
    });
    const width = PAD * 2 + depths.length * W + (depths.length - 1) * GX;
    const skips = data.edges.some((e) => Math.abs((depth.get(e.source) ?? 0) - (depth.get(e.target) ?? 0)) > 1);
    // edges that jump a column run along a lane under the cards instead of behind them
    const lane = height + 10;
    return { pos, width, height: skips ? height + 22 : height, lane, depths, minDepth: depths[0], maxDepth: depths[depths.length - 1] };
  }, [data, rootId]);

  // Shrink a wide map to fit the page, down to a size that is still readable. Past that it scrolls.
  const box = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState(0);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new ResizeObserver(() => setRoom(el.clientWidth));
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  const zoom = room ? Math.max(0.68, Math.min(1, room / layout.width)) : 1;

  return (
    <div className="impact">
      <div className="impact__legend">
        {layout.minDepth < 0 ? <span>It relies on</span> : <span />}
        {layout.maxDepth > 0 ? <span>Affected if it fails</span> : <span />}
      </div>
      <div className="impact__scroll" ref={box}>
        <div className="impact__canvas" style={{ width: layout.width, height: layout.height, zoom }}>
          <svg width={layout.width} height={layout.height} className="impact__edges" aria-hidden>
            {data.edges.map((e) => {
              // a relationship reads "source relies on target": draw from the target to what relies on it
              const a = layout.pos.get(e.target);
              const b = layout.pos.get(e.source);
              if (!a || !b) return null;
              const x1 = a.x + W;
              const y1 = a.y + H / 2;
              const x2 = b.x;
              const y2 = b.y + H / 2;
              const mx = (x1 + x2) / 2;
              const jumps = x2 - x1 > W + GX + 1;
              const L = layout.lane;
              const d = jumps
                ? `M${x1},${y1} C${x1 + GX / 2},${y1} ${x1 + GX / 2},${L} ${x1 + GX},${L} L${x2 - GX},${L} C${x2 - GX / 2},${L} ${x2 - GX / 2},${y2} ${x2 - 6},${y2}`
                : `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2 - 6},${y2}`;
              return (
                <g key={`${e.source}-${e.target}-${e.kind}`}>
                  <path d={d} className="impact__edge" />
                  <path d={`M${x2 - 7},${y2 - 4} L${x2 - 1},${y2} L${x2 - 7},${y2 + 4}`} className="impact__arrow" />
                </g>
              );
            })}
          </svg>
          {data.nodes.map((n) => {
            const p = layout.pos.get(n.id)!;
            const I = ICON[n.ci_type] ?? Desktop;
            return (
              <button
                key={n.id}
                className={`inode ${n.id === rootId ? "is-root" : ""} ${n.status === "retired" ? "is-off" : ""}`}
                style={{ left: p.x, top: p.y, width: W, height: H }}
                onClick={() => n.id !== rootId && nav(`/items/${n.id}?tab=impact`)}
                title={n.name}
              >
                <span className="inode__icon">
                  <I size={16} />
                </span>
                <span className="inode__text">
                  <span className="inode__name">{n.name}</span>
                  <span className="inode__sub">
                    {TYPE_LABEL[n.ci_type]}
                    {n.criticality === "critical" || n.criticality === "high" ? ` · ${n.criticality}` : ""}
                  </span>
                </span>
                {n.open_incidents ? <span className="inode__count" aria-label={`${n.open_incidents} open incidents`}>{n.open_incidents}</span> : null}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function ImpactPanel({ itemId }: { itemId: number }) {
  const q = useQuery({ queryKey: ["impact", itemId], queryFn: () => get<Impact>(`/items/${itemId}/impact`) });
  if (q.error) return <ErrorNote error={q.error} />;
  if (!q.data) return <div className="skeleton" style={{ height: 200 }} />;
  const d = q.data;
  if (d.nodes.length <= 1)
    return (
      <section className="panel">
        <Empty icon={<TreeStructure size={22} />} title="Nothing linked yet">
          Link this item to the services and servers around it under Links. Then this view shows what breaks if it does.
        </Empty>
      </section>
    );
  const downstream = d.nodes.filter((n) => n.depth > 0);
  const services = downstream.filter((n) => ["application", "business_service", "database"].includes(n.ci_type));
  return (
    <div className="stack" style={{ gap: 16 }}>
      <section className="panel">
        <div className="panel__head">
          <h2>Impact</h2>
          <div className="spacer" />
          <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
            {downstream.length
              ? `If this fails, ${downstream.length} item${downstream.length === 1 ? "" : "s"} feel it${services.length ? `, including ${services.slice(0, 2).map((s) => s.name).join(" and ")}` : ""}.`
              : "Nothing else relies on this."}
          </span>
        </div>
        <ImpactGraph data={d} rootId={itemId} />
      </section>
      <div className="grid-2" style={{ alignItems: "start" }}>
        <section className="panel">
          <div className="panel__head">
            <h2>Open incidents here and downstream</h2>
          </div>
          {d.incidents.length ? (
            <ul className="up-next">
              {d.incidents.map((t) => (
                <li key={t.id}>
                  <Link to={`/desk/${t.number}`} style={{ gridTemplateColumns: "40px minmax(0,1fr) auto" }}>
                    <PriorityTag priority={t.priority} />
                    <span style={{ minWidth: 0 }}>
                      <span className="up-next__title" style={{ display: "block" }}>{t.title}</span>
                      <span className="faint up-next__who mono">{t.ref}</span>
                    </span>
                    <TicketStatus status={t.status} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <div className="panel__body muted">None.</div>
          )}
        </section>
        <section className="panel">
          <div className="panel__head">
            <h2>Planned changes nearby</h2>
          </div>
          {d.changes.length ? (
            <ul className="up-next">
              {d.changes.map((c) => (
                <li key={c.id}>
                  <Link to={`/changes/${c.number}`} style={{ gridTemplateColumns: "minmax(0,1fr) auto" }}>
                    <span style={{ minWidth: 0 }}>
                      <span className="up-next__title" style={{ display: "block" }}>{c.title}</span>
                      <span className="faint up-next__who">{windowText(c.planned_start, c.planned_end)}</span>
                    </span>
                    <Badge tone={CHANGE_STATUS[c.status].tone} dot>
                      {CHANGE_STATUS[c.status].label}
                    </Badge>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <div className="panel__body muted">None scheduled.</div>
          )}
        </section>
      </div>
    </div>
  );
}
