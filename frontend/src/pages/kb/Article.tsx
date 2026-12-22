import { ArrowLeft, LockSimple, PencilSimple, ThumbsDown, ThumbsUp } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { get, post, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { date } from "../../lib/format";
import { Badge, ErrorNote } from "../../ui";
import { Markdown } from "../../ui/markdown";

export default function Article() {
  const { id } = useParams();
  const { can } = useSession();
  const [voted, setVoted] = useState<boolean | null>(null);
  const a = useQuery({ queryKey: ["kb", Number(id)], queryFn: () => get<Schemas["ArticleOut"]>(`/kb/${id}`, { view: true }), staleTime: Infinity });
  if (a.error) return <div className="page"><ErrorNote error={a.error} /></div>;
  if (!a.data) return <div className="page" />;
  const art = a.data;
  const vote = async (helpful: boolean) => {
    setVoted(helpful);
    await post(`/kb/${art.id}/feedback`, { helpful }).catch(() => undefined);
  };
  return (
    <div className="page article">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <Link to="/kb" className="crumbs__back">
          <ArrowLeft size={14} /> Knowledge base
        </Link>
        {can("agent") ? (
          <Link to={`/kb/${art.id}/edit`} className="btn btn--ghost btn--sm">
            <PencilSimple size={14} /> Edit
          </Link>
        ) : null}
      </div>
      <header className="article__head">
        <div className="row" style={{ gap: 8, marginBottom: 10 }}>
          {art.category ? <span className="article__cat">{art.category.name}</span> : null}
          {art.status !== "published" ? <Badge tone="amber">{art.status === "draft" ? "Draft" : "Archived"}</Badge> : null}
          {art.internal ? (
            <Badge tone="amber">
              <LockSimple size={11} weight="bold" /> IT only
            </Badge>
          ) : null}
        </div>
        <h1 className="article__title">{art.title}</h1>
        <div className="faint" style={{ marginTop: 8, fontSize: "var(--text-sm)" }}>
          {art.author ? `${art.author.name} · ` : ""}Updated {date(art.updated_at)}
        </div>
      </header>
      <Markdown source={art.body} className="article__body" />
      {art.status === "published" ? (
        <footer className="article__foot">
          {voted === null ? (
            <>
              <span>Did this help?</span>
              <button className="vote" onClick={() => vote(true)}>
                <ThumbsUp size={15} /> Yes
              </button>
              <button className="vote" onClick={() => vote(false)}>
                <ThumbsDown size={15} /> No
              </button>
            </>
          ) : voted ? (
            <span>Glad it helped.</span>
          ) : (
            <span>
              Sorry it didn't. <Link to={`/portal/report?title=${encodeURIComponent(art.title)}`}>Ask IT directly</Link> and mention this article.
            </span>
          )}
        </footer>
      ) : null}
    </div>
  );
}
