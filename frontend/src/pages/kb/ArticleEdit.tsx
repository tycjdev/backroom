import { ArrowLeft, ClockCounterClockwise } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { get, post, put, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { ago } from "../../lib/format";
import { Button, Dialog, Field, Select, useToast } from "../../ui";
import { Markdown } from "../../ui/markdown";
import type { Ticket } from "../desk/parts";

type Art = Schemas["ArticleOut"];

const STARTER = `## Symptoms

What the person sees.

## Fix

1. First step
2. Second step

## If that doesn't work

Raise a ticket and mention this article.
`;

function Versions({ id, open, onOpenChange }: { id: number; open: boolean; onOpenChange: (v: boolean) => void }) {
  const v = useQuery({ queryKey: ["kb", id, "versions"], queryFn: () => get<Schemas["VersionOut"][]>(`/kb/${id}/versions`), enabled: open });
  const [pick, setPick] = useState<number | null>(null);
  const shown = v.data?.find((x) => x.version === pick) ?? v.data?.[0];
  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title="Earlier versions">
      <div className="versions">
        <ul>
          {v.data?.map((x) => (
            <li key={x.id}>
              <button className={shown?.version === x.version ? "is-on" : ""} onClick={() => setPick(x.version)}>
                <b>Version {x.version}</b>
                <span className="faint">
                  {x.author?.name ?? "Someone"} · {ago(x.created_at)}
                </span>
              </button>
            </li>
          ))}
        </ul>
        {shown ? (
          <div className="versions__body">
            <h3>{shown.title}</h3>
            <Markdown source={shown.body} />
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}

export default function ArticleEdit() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const fromTicket = params.get("from");
  const isNew = !id;
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState(false);
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => get<Schemas["CategoryOut"][]>("/categories") });
  const existing = useQuery({ queryKey: ["kb", Number(id), "edit"], queryFn: () => get<Art>(`/kb/${id}`), enabled: !isNew });
  const source = useQuery({ queryKey: ["ticket", Number(fromTicket)], queryFn: () => get<Ticket>(`/tickets/${fromTicket}`), enabled: !!fromTicket });
  const f = useForm({ title: "", body: STARTER, status: "draft", internal: false, category_id: "" });

  useEffect(() => {
    if (existing.data) {
      const a = existing.data;
      f.reset({ title: a.title, body: a.body, status: a.status, internal: a.internal, category_id: a.category ? String(a.category.id) : "" });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [existing.data]);
  useEffect(() => {
    if (source.data && isNew) {
      const t = source.data;
      f.reset({
        title: t.title,
        body: `## Symptoms\n\n${t.description || "What the person sees."}\n\n## Fix\n\n${t.resolution_note || "1. First step"}\n`,
        status: "draft",
        internal: false,
        category_id: t.category ? String(t.category.id) : "",
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source.data]);

  const v = f.values;
  const save = async (status: string) => {
    setBusy(true);
    try {
      const body = { title: v.title, body: v.body, status, internal: v.internal, category_id: v.category_id ? Number(v.category_id) : null };
      const a = isNew ? await post<Art>("/kb", body) : await put<Art>(`/kb/${id}`, body);
      if (isNew && fromTicket) await post(`/tickets/${fromTicket}/articles`, { article_id: a.id }).catch(() => undefined);
      qc.invalidateQueries({ queryKey: ["kb"] });
      toast(status === "published" ? "Published" : status === "archived" ? "Archived" : "Draft saved");
      nav(`/kb/${a.id}`);
    } catch (e) {
      f.fail(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page page--wide">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <Link to={isNew ? "/kb" : `/kb/${id}`} className="crumbs__back">
          <ArrowLeft size={14} /> {isNew ? "Knowledge base" : "Back to the article"}
        </Link>
        <div className="row" style={{ gap: 8 }}>
          {!isNew ? (
            <Button variant="ghost" onClick={() => setHistory(true)}>
              <ClockCounterClockwise size={15} /> Version {existing.data?.version}
            </Button>
          ) : null}
          {!isNew && v.status !== "archived" ? (
            <Button variant="ghost" onClick={() => save("archived")} disabled={busy}>
              Archive
            </Button>
          ) : null}
          <Button onClick={() => save("draft")} disabled={busy || v.title.trim().length < 3}>
            {v.status === "published" ? "Unpublish" : "Save draft"}
          </Button>
          <Button variant="primary" onClick={() => save("published")} busy={busy} disabled={v.title.trim().length < 3}>
            {v.status === "published" ? "Update" : "Publish"}
          </Button>
        </div>
      </div>
      {fromTicket && source.data ? (
        <div className="quiet-box" style={{ marginBottom: 12 }}>
          Started from {source.data.ref}. Take out anything personal before you publish.
        </div>
      ) : null}
      <div className="editor">
        <div className="editor__pane">
          <input className="editor__title" value={v.title} onChange={(e) => f.set("title", e.target.value)} placeholder="Title people would search for" aria-label="Title" />
          {f.errors.title ? <div className="field__error">{f.errors.title}</div> : null}
          <div className="editor__opts">
            <Field label="Category">
              {(fid) => (
                <Select id={fid} value={v.category_id} onChange={(e) => f.set("category_id", e.target.value)}>
                  <option value="">None</option>
                  {categories.data?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <label className="check" style={{ alignSelf: "end", height: 34 }}>
              <input type="checkbox" checked={v.internal} onChange={(e) => f.set("internal", e.target.checked)} />
              IT only, hide from the portal
            </label>
          </div>
          <textarea className="editor__body" value={v.body} onChange={(e) => f.set("body", e.target.value)} aria-label="Article body in Markdown" spellCheck />
          {f.formError ? <div className="field__error">{f.formError}</div> : null}
        </div>
        <div className="editor__preview">
          <div className="editor__preview-label">Preview</div>
          <h1 className="article__title" style={{ fontSize: 26 }}>
            {v.title || <span className="faint">Untitled</span>}
          </h1>
          <Markdown source={v.body} className="article__body" />
        </div>
      </div>
      {!isNew ? <Versions id={Number(id)} open={history} onOpenChange={setHistory} /> : null}
    </div>
  );
}
