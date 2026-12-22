import { BookOpenText, LockSimple, MagnifyingGlass, PencilSimple, Plus } from "@phosphor-icons/react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { ago } from "../../lib/format";
import { Badge, Empty, ErrorNote, Input, PageHead } from "../../ui";
import { useDebounced } from "../../ui/pickers";

type Row = Schemas["ArticleRow"];

export default function Kb() {
  const { can } = useSession();
  const staff = can("agent", "approver", "auditor");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("published");
  const dq = useDebounced(q, 250);
  const list = useQuery({
    queryKey: ["kb", "list", dq, staff ? status : "published"],
    queryFn: () => get<Page<Row>>("/kb", { q: dq, status: staff ? status : undefined, limit: 100 }),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="page page--narrow">
      <PageHead
        title="Knowledge base"
        sub={staff ? "Fixes and how-tos. Published articles show in the portal unless marked internal." : "Answers to common questions, written by IT."}
        actions={
          can("agent") ? (
            <Link to="/kb/new" className="btn btn--primary">
              <Plus size={15} weight="bold" /> Write an article
            </Link>
          ) : null
        }
      />
      <div className="row" style={{ gap: 12, marginBottom: 16 }}>
        <div className="search search--big" style={{ flex: 1 }}>
          <MagnifyingGlass size={16} />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search articles" aria-label="Search articles" />
        </div>
        {staff ? (
          <div className="segmented">
            {["published", "draft", "archived"].map((s) => (
              <button key={s} className={status === s ? "is-on" : ""} onClick={() => setStatus(s)}>
                {s[0].toUpperCase() + s.slice(1)}
              </button>
            ))}
          </div>
        ) : null}
      </div>
      {list.error ? <ErrorNote error={list.error} /> : null}
      {list.data && !list.data.items.length ? (
        <section className="panel">
          <Empty icon={<BookOpenText size={22} />} title={dq ? "No articles match that" : "No articles yet"}>
            {dq ? "Try other words." : can("agent") ? "Write the fix for the ticket you just closed. It saves the next person the call." : "IT hasn't published any yet."}
          </Empty>
        </section>
      ) : (
        <ul className="articles">
          {list.data?.items.map((a) => (
            <li key={a.id}>
              <Link to={`/kb/${a.id}`} className="article-row">
                <span className="article-row__title">
                  {a.title}
                  {a.internal ? (
                    <Badge tone="amber">
                      <LockSimple size={11} weight="bold" /> Internal
                    </Badge>
                  ) : null}
                </span>
                <span className="article-row__excerpt">{a.excerpt}</span>
                <span className="article-row__meta">
                  {a.category ? <span>{a.category.name}</span> : null}
                  <span>Updated {ago(a.updated_at)}</span>
                  {staff ? <span>{a.views} views</span> : null}
                  {staff && a.helpful + a.not_helpful ? (
                    <span>{Math.round((a.helpful / (a.helpful + a.not_helpful)) * 100)}% found it helpful</span>
                  ) : null}
                </span>
              </Link>
              {can("agent") ? (
                <Link to={`/kb/${a.id}/edit`} className="btn btn--ghost btn--sm btn--icon article-row__edit" aria-label={`Edit ${a.title}`}>
                  <PencilSimple size={14} />
                </Link>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
