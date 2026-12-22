import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get } from "../../api/client";
import { money } from "../../lib/format";
import { TYPE_PLURAL } from "../../lib/labels";
import { Button, Empty, ErrorNote, PageHead, Select } from "../../ui";
import { HBars, StackedColumns } from "../../ui/charts";

interface Costs {
  year: number;
  currency: string;
  total: string;
  hardware: string;
  software: string;
  by_month: { month: number; hardware: string; software: string }[];
  by_category: { category: string; amount: string }[];
  by_department: { department: string; amount: string }[];
}
interface Seats {
  currency: string;
  total_wasted: string;
  rows: { licence_id: number; licence: string; product: string; seats_total: number | null; seats_used: number; unused: number | null; annual_cost: string; cost_per_seat: string | null; wasted: string }[];
}
interface Forecast {
  currency: string;
  overdue: { count: number; cost: string; unpriced: number };
  quarters: { year: number; quarter: number; count: number; cost: string; unpriced: number }[];
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export default function Money() {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [asTable, setAsTable] = useState(false);
  const costs = useQuery({ queryKey: ["costs", year], queryFn: () => get<Costs>("/reports/costs", { year }) });
  const seats = useQuery({ queryKey: ["seat-usage"], queryFn: () => get<Seats>("/reports/seat-usage") });
  const forecast = useQuery({ queryKey: ["refresh-forecast"], queryFn: () => get<Forecast>("/reports/refresh-forecast") });
  const c = costs.data;
  const cur = c?.currency ?? "PHP";
  const nextFour = forecast.data?.quarters.slice(0, 4) ?? [];
  const nextYearCost = nextFour.reduce((a, q) => a + Number(q.cost), 0) + Number(forecast.data?.overdue.cost ?? 0);
  const maxQ = Math.max(1, ...(forecast.data?.quarters.map((q) => q.count) ?? [1]), forecast.data?.overdue.count ?? 0);
  return (
    <div className="page">
      <PageHead
        title="Money"
        sub="What IT costs, where seats go unused, and what needs replacing next."
        actions={
          <Select style={{ width: 110 }} value={year} onChange={(e) => setYear(Number(e.target.value))} aria-label="Year">
            {[thisYear + 1, thisYear, thisYear - 1, thisYear - 2, thisYear - 3].map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </Select>
        }
      />
      {costs.error ? <ErrorNote error={costs.error} /> : null}
      {c ? (
        <div className="stats">
          <div className="stat">
            <div className="stat__label">Spent in {year}</div>
            <div className="stat__value num">{money(c.total, cur)}</div>
          </div>
          <div className="stat">
            <div className="stat__label">Hardware bought</div>
            <div className="stat__value num">{money(c.hardware, cur)}</div>
          </div>
          <div className="stat">
            <div className="stat__label">Software and subscriptions</div>
            <div className="stat__value num">{money(c.software, cur)}</div>
          </div>
          <div className="stat">
            <div className="stat__label">Paid for, not used</div>
            <div className="stat__value num" style={{ color: Number(seats.data?.total_wasted ?? 0) > 0 ? "var(--amber)" : undefined }}>
              {money(seats.data?.total_wasted ?? 0, cur)}
            </div>
            <div className="stat__note">a year, in unused seats</div>
          </div>
        </div>
      ) : null}
      <section className="panel">
        <div className="panel__head">
          <h2 style={{ flex: 1 }}>Spend by month</h2>
          <div className="legend" aria-hidden={asTable}>
            <span>
              <i className="chart__swatch" style={{ background: "var(--chart-1)" }} /> Hardware
            </span>
            <span>
              <i className="chart__swatch" style={{ background: "var(--chart-2)" }} /> Software
            </span>
          </div>
          <Button size="sm" variant="ghost" onClick={() => setAsTable((v) => !v)}>
            {asTable ? "Show chart" : "Show as table"}
          </Button>
        </div>
        <div className="panel__body">
          {c && !asTable ? (
            Number(c.total) === 0 ? (
              <Empty title={`Nothing recorded for ${year}`}>Purchase costs on devices and licence costs feed this view.</Empty>
            ) : (
              <StackedColumns
                currency={cur}
                series={["Hardware", "Software"]}
                colors={["var(--chart-1)", "var(--chart-2)"]}
                data={c.by_month.map((m) => ({ label: MONTHS[m.month - 1], values: [Number(m.hardware), Number(m.software)] }))}
              />
            )
          ) : null}
          {c && asTable ? (
            <div className="table-wrap"><table className="table">
              <thead>
                <tr>
                  <th>Month</th>
                  <th className="t-right">Hardware</th>
                  <th className="t-right">Software</th>
                  <th className="t-right">Total</th>
                </tr>
              </thead>
              <tbody>
                {c.by_month.map((m) => (
                  <tr key={m.month}>
                    <td>{MONTHS[m.month - 1]}</td>
                    <td className="t-right num">{money(m.hardware, cur)}</td>
                    <td className="t-right num">{money(m.software, cur)}</td>
                    <td className="t-right num">{money(Number(m.hardware) + Number(m.software), cur)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          ) : null}
        </div>
      </section>
      <div className="grid-2" style={{ marginTop: 16 }}>
        <section className="panel">
          <div className="panel__head">
            <h2>By department</h2>
          </div>
          <div className="panel__body">
            {c?.by_department.length ? (
              <HBars currency={cur} color="var(--chart-1)" rows={c.by_department.map((d) => ({ label: d.department, value: Number(d.amount) }))} />
            ) : (
              <span className="muted">No spend this year.</span>
            )}
          </div>
        </section>
        <section className="panel">
          <div className="panel__head">
            <h2>By category</h2>
          </div>
          <div className="panel__body">
            {c?.by_category.length ? (
              <HBars
                currency={cur}
                color="var(--chart-1)"
                rows={c.by_category.map((d) => ({ label: d.category === "software" ? "Software" : TYPE_PLURAL[d.category] ?? d.category, value: Number(d.amount) }))}
              />
            ) : (
              <span className="muted">No spend this year.</span>
            )}
          </div>
        </section>
      </div>
      <section className="panel" style={{ marginTop: 16 }}>
        <div className="panel__head">
          <h2 style={{ flex: 1 }}>Replacement forecast</h2>
          <span className="muted num">Next 12 months: {money(nextYearCost, cur)}</span>
        </div>
        <div className="panel__body">
          {forecast.data ? (
            <div className="quarters">
              <Link to="/devices?status=" className={`quarter ${forecast.data.overdue.count ? "quarter--overdue" : ""}`}>
                <div className="quarter__label">Overdue</div>
                <div className="quarter__count num">{forecast.data.overdue.count}</div>
                <div className="quarter__cost num">{money(forecast.data.overdue.cost, cur)}</div>
              </Link>
              {forecast.data.quarters.map((q) => (
                <div key={`${q.year}-${q.quarter}`} className="quarter">
                  <div className="quarter__label">
                    Q{q.quarter} {q.year}
                  </div>
                  <div className="quarter__count num">{q.count}</div>
                  <div className="quarter__cost num">{q.count ? money(q.cost, cur) : "—"}</div>
                  <div className="quarter__bar" style={{ width: `${(q.count / maxQ) * 100}%`, opacity: q.count ? 1 : 0 }} />
                </div>
              ))}
            </div>
          ) : null}
          <p className="muted" style={{ marginTop: 12, fontSize: "var(--text-sm)" }}>
            Devices count in the quarter their refresh is due. Costs use each model's replacement price, or what was paid last time.
          </p>
        </div>
      </section>
      <section className="panel" style={{ marginTop: 16 }}>
        <div className="panel__head">
          <h2>Seats paid for and not used</h2>
        </div>
        <div className="table-wrap"><table className="table">
          <thead>
            <tr>
              <th>Licence</th>
              <th className="t-right">In use</th>
              <th className="t-right">Unused</th>
              <th className="t-right">Per seat a year</th>
              <th className="t-right">Unused cost a year</th>
            </tr>
          </thead>
          <tbody>
            {seats.data?.rows.filter((r) => r.seats_total !== null).map((r) => (
              <tr key={r.licence_id}>
                <td>
                  <Link className="link" to={`/licences/${r.licence_id}`}>
                    {r.licence}
                  </Link>
                </td>
                <td className="t-right num">
                  {r.seats_used} / {r.seats_total}
                </td>
                <td className="t-right num">{r.unused}</td>
                <td className="t-right num">{r.cost_per_seat ? money(r.cost_per_seat, cur) : "—"}</td>
                <td className="t-right num" style={{ fontWeight: Number(r.wasted) > 0 ? 600 : 400 }}>
                  {money(r.wasted, cur)}
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
        {seats.data && seats.data.rows.length === 0 ? <Empty title="No licences yet" /> : null}
      </section>
    </div>
  );
}
