import { useEffect, useRef, useState } from "react";
import { money } from "../lib/format";

export interface StackDatum {
  label: string;
  values: number[]; // one per series, bottom to top
}

/** Stacked columns with a 2px gap between segments, rounded top, hover tooltip. */
export function StackedColumns({
  data,
  series,
  colors,
  currency,
  height = 220,
}: {
  data: StackDatum[];
  series: string[];
  colors: string[];
  currency: string;
  height?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(720);
  useEffect(() => {
    if (!box.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, Math.round(e.contentRect.width))));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);
  const padL = 56;
  const padB = 24;
  const H = height;
  const max = Math.max(1, ...data.map((d) => d.values.reduce((a, b) => a + b, 0)));
  const step = niceStep(max / 4);
  const top = Math.ceil(max / step) * step;
  const plotW = W - padL - 8;
  const plotH = H - padB - 8;
  const colW = plotW / data.length;
  const barW = Math.min(36, colW * 0.62);
  const y = (v: number) => 8 + plotH - (v / top) * plotH;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  return (
    <div className="chart" ref={box}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Spend by month, ${series.join(" and ")}`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={padL} x2={W - 8} y1={y(t)} y2={y(t)} stroke="var(--chart-grid)" />
            <text x={padL - 8} y={y(t) + 4} textAnchor="end" className="chart__tick">
              {compact(t)}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const cx = padL + colW * i + colW / 2;
          let acc = 0;
          const segs = d.values.map((v, s) => {
            const y0 = y(acc);
            acc += v;
            const y1 = y(acc);
            return { s, y0, y1, v };
          });
          const topSeg = [...segs].reverse().find((sg) => sg.v > 0);
          return (
            <g key={d.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={cx - colW / 2} y={8} width={colW} height={plotH} fill="transparent" />
              {hover === i ? <rect x={cx - colW / 2 + 2} y={8} width={colW - 4} height={plotH} fill="var(--hover)" rx="4" /> : null}
              {segs.map((sg) => {
                if (sg.v <= 0) return null;
                const h = Math.max(1, sg.y0 - sg.y1 - (sg === topSeg ? 0 : 2));
                const isTop = sg === topSeg;
                return isTop ? (
                  <path key={sg.s} d={roundedTop(cx - barW / 2, sg.y1, barW, h, Math.min(4, h))} fill={colors[sg.s]} />
                ) : (
                  <rect key={sg.s} x={cx - barW / 2} y={sg.y1 + 2} width={barW} height={Math.max(1, sg.y0 - sg.y1 - 2)} fill={colors[sg.s]} />
                );
              })}
              <text x={cx} y={H - 6} textAnchor="middle" className="chart__tick">
                {d.label}
              </text>
            </g>
          );
        })}
      </svg>
      {hover !== null ? (
        <div className="chart__tip" style={{ left: `${((padL + colW * hover + colW / 2) / W) * 100}%` }}>
          <div className="chart__tip-title">{data[hover].label}</div>
          {series.map((s, k) => (
            <div key={s} className="chart__tip-row">
              <span className="chart__swatch" style={{ background: colors[k] }} />
              {s}
              <span className="num">{money(data[hover].values[k], currency)}</span>
            </div>
          ))}
          <div className="chart__tip-row chart__tip-total">
            Total <span className="num">{money(data[hover].values.reduce((a, b) => a + b, 0), currency)}</span>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** Single-series horizontal bars with the value at the end. */
export function HBars({
  rows,
  color,
  currency,
  format,
}: {
  rows: { label: string; value: number; note?: string }[];
  color: string;
  currency?: string;
  format?: (v: number) => string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const show = format ?? ((v: number) => money(v, currency ?? "USD"));
  return (
    <div className="hbars">
      {rows.map((r) => (
        <div key={r.label} className="hbar">
          <div className="hbar__label">{r.label}</div>
          <div className="hbar__track">
            <span style={{ width: `${(r.value / max) * 100}%`, background: color }} />
          </div>
          <div className="hbar__value num">{show(r.value)}</div>
        </div>
      ))}
    </div>
  );
}

export interface LinePoint {
  label: string; // shown on the axis and in the tooltip
  values: number[]; // one per series
}

/** Lines over time with a crosshair and a tooltip for the nearest point. 2px lines, no area fill. */
export function Lines({
  data,
  series,
  colors,
  height = 220,
  label,
  tipTitle,
}: {
  data: LinePoint[];
  series: string[];
  colors: string[];
  height?: number;
  label: string;
  tipTitle?: (i: number) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(720);
  useEffect(() => {
    if (!box.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, Math.round(e.contentRect.width))));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);
  const padL = 36;
  const padR = 12;
  const padT = 10;
  const padB = 24;
  const H = height;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const max = Math.max(1, ...data.flatMap((d) => d.values));
  const step = Math.max(1, niceStep(max / 4));
  const top = Math.ceil(max / step) * step;
  const n = data.length;
  const x = (i: number) => padL + (n <= 1 ? plotW / 2 : (i / (n - 1)) * plotW);
  const y = (v: number) => padT + plotH - (v / top) * plotH;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(plotW / 70))));
  const pick = (clientX: number) => {
    const rect = box.current?.getBoundingClientRect();
    if (!rect || n === 0) return;
    const px = ((clientX - rect.left) / rect.width) * W;
    const i = Math.round(((px - padL) / plotW) * (n - 1));
    setHover(Math.min(n - 1, Math.max(0, i)));
  };
  return (
    <div className="chart" ref={box}>
      <svg
        width={W}
        height={H}
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={label}
        onMouseMove={(e) => pick(e.clientX)}
        onMouseLeave={() => setHover(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} stroke="var(--chart-grid)" />
            <text x={padL - 8} y={y(t) + 4} textAnchor="end" className="chart__tick">
              {compact(t)}
            </text>
          </g>
        ))}
        {data.map((d, i) =>
          (i % every === 0 && n - 1 - i >= every) || i === n - 1 ? (
            <text key={d.label} x={x(i)} y={H - 6} textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"} className="chart__tick">
              {d.label}
            </text>
          ) : null,
        )}
        {hover !== null ? <line x1={x(hover)} x2={x(hover)} y1={padT} y2={padT + plotH} stroke="var(--line-strong)" /> : null}
        {series.map((s, k) => (
          <path
            key={s}
            d={data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.values[k]).toFixed(1)}`).join("")}
            fill="none"
            stroke={colors[k]}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ))}
        {hover !== null
          ? series.map((s, k) => (
              <circle key={s} cx={x(hover)} cy={y(data[hover].values[k])} r={4} fill={colors[k]} stroke="var(--surface)" strokeWidth={2} />
            ))
          : null}
      </svg>
      {hover !== null ? (
        <div className="chart__tip" style={{ left: `${Math.min(85, Math.max(15, (x(hover) / W) * 100))}%` }}>
          <div className="chart__tip-title">{tipTitle ? tipTitle(hover) : data[hover].label}</div>
          {series.map((s, k) => (
            <div key={s} className="chart__tip-row">
              <span className="chart__swatch" style={{ background: colors[k] }} />
              {s}
              <span className="num">{data[hover].values[k]}</span>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function niceStep(raw: number): number {
  if (raw <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(raw));
  const n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

export function compact(v: number): string {
  return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(v);
}

function roundedTop(x: number, y: number, w: number, h: number, r: number): string {
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}
