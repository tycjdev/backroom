import { CheckCircle, Lightning } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { get, type Schemas } from "../../api/client";
import { ago } from "../../lib/format";
import { CHANGE_TYPE, RISK, windowText } from "../../lib/itil";
import { Badge, Empty, ErrorNote, PageHead } from "../../ui";

export function useMyApprovals(enabled = true) {
  return useQuery({
    queryKey: ["approvals"],
    queryFn: () => get<Schemas["PendingApproval"][]>("/me/approvals"),
    enabled,
    refetchInterval: 60_000,
  });
}

export default function Approvals() {
  const q = useMyApprovals();
  return (
    <div className="page page--narrow">
      <PageHead title="Your approvals" sub="Changes waiting for your yes or no. Open one to see the plan, what it touches and anything it clashes with." />
      {q.error ? <ErrorNote error={q.error} /> : null}
      {q.data && !q.data.length ? (
        <section className="panel">
          <Empty icon={<CheckCircle size={22} />} title="Nothing waiting on you">
            When someone sends a change for your approval, it shows up here and you get a notification.
          </Empty>
        </section>
      ) : (
        <ul className="articles">
          {q.data?.map(({ change: c, requested_at }) => (
            <li key={c.id}>
              <Link to={`/changes/${c.number}`} className="article-row">
                <span className="article-row__title">
                  {c.change_type === "emergency" ? <Lightning size={15} weight="fill" style={{ color: "var(--red)" }} /> : null}
                  {c.title}
                </span>
                <span className="article-row__meta">
                  <span className="mono">{c.ref}</span>
                  <span>{windowText(c.planned_start, c.planned_end)}</span>
                  <span>{CHANGE_TYPE[c.change_type].label}</span>
                  <Badge tone={RISK[c.risk].tone} outline>
                    {RISK[c.risk].label}
                  </Badge>
                  <span>Asked {ago(requested_at)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
