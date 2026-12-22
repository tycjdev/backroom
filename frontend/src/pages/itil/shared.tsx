import { ArrowsClockwise, CheckCircle, ChatText, FileText, Flag, LinkSimple, Plus, XCircle } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { post, type Schemas } from "../../api/client";
import { ago, dateTime } from "../../lib/format";
import { CHANGE_STATUS, PROBLEM_STATUS } from "../../lib/itil";
import { Avatar, Button, Tip, useToast } from "../../ui";
import { Markdown } from "../../ui/markdown";

type Act = Schemas["ActivityOut"];

function line(a: Act, entity: "problem" | "change"): { icon: React.ReactNode; text: React.ReactNode } | null {
  const who = <b>{a.author?.name ?? "Backroom"}</b>;
  const d = a.data as Record<string, unknown>;
  const label = (s: unknown) => (entity === "problem" ? PROBLEM_STATUS : CHANGE_STATUS)[String(s)]?.label.toLowerCase() ?? String(s);
  switch (a.kind) {
    case "created":
      return { icon: <Plus size={13} />, text: <>{who} opened this</> };
    case "status":
      return { icon: <ArrowsClockwise size={13} />, text: <>{who} moved it to {label(d.to)}{d.round && Number(d.round) > 1 ? ` (round ${d.round})` : ""}</> };
    case "linked":
      return { icon: <LinkSimple size={13} />, text: <>{who} linked {(d.tickets as string[]).join(", ")}</> };
    case "unlinked":
      return { icon: <LinkSimple size={13} />, text: <>{who} unlinked {(d.tickets as string[]).join(", ")}</> };
    case "field":
      return { icon: <FileText size={13} />, text: <>{who} updated the {String(d.field).replace("_", " ")}</> };
    case "published":
      return { icon: <FileText size={13} />, text: <>{who} put the workaround in the <Link to={`/kb/${d.article_id}`}>knowledge base</Link></> };
    case "resolved": {
      const n = (d.incidents_resolved as string[])?.length ?? 0;
      return { icon: <Flag size={13} weight="fill" />, text: <>{who} resolved it{n ? ` and ${n} linked incident${n === 1 ? "" : "s"}` : ""}</> };
    }
    case "change":
      return {
        icon: <ArrowsClockwise size={13} />,
        text: (
          <>
            <Link to={`/changes/${d.number}`}>{String(d.change)}</Link> {d.outcome ? `${String(d.outcome)}` : "raised for this"}: {String(d.title)}
          </>
        ),
      };
    case "decision":
      return {
        icon: d.decision === "approved" ? <CheckCircle size={13} weight="fill" /> : <XCircle size={13} weight="fill" />,
        text: <>{who} {String(d.decision)}</>,
      };
    default:
      return null;
  }
}

/** Notes and events, oldest first, with a box to add a note. */
export function ActivityFeed({ items, entity, postTo, canNote, queryKey }: { items: Act[]; entity: "problem" | "change"; postTo: string; canNote: boolean; queryKey: unknown[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [body, setBody] = useState("");
  const add = useMutation({
    mutationFn: () => post(postTo, { body }),
    onSuccess: () => {
      setBody("");
      qc.invalidateQueries({ queryKey });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't add the note.", "error"),
  });
  return (
    <div>
      <ol className="thread" style={{ marginBottom: 12 }}>
        {items.map((a) => {
          if (a.body && (a.kind === "note" || a.kind === "decision" || a.kind === "status" || a.kind === "resolved")) {
            const head = a.kind === "note" ? null : line(a, entity);
            return (
              <li key={a.id} className="msg">
                <Avatar name={a.author?.name ?? "?"} />
                <div className="msg__card">
                  <div className="msg__head">
                    {head ? <span className="muted">{head.text}</span> : <b>{a.author?.name ?? "Someone"}</b>}
                    <Tip label={dateTime(a.created_at)}>
                      <span className="faint">{ago(a.created_at)}</span>
                    </Tip>
                  </div>
                  <Markdown source={a.body} />
                </div>
              </li>
            );
          }
          const l = line(a, entity);
          if (!l) return null;
          return (
            <li key={a.id} className="ev">
              <span className="ev__icon">{l.icon}</span>
              <span>{l.text}</span>
              <span className="faint"> · {ago(a.created_at)}</span>
            </li>
          );
        })}
      </ol>
      {canNote ? (
        <div className="composer">
          <textarea
            className="composer__input"
            rows={3}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Add a note for the team. Markdown works."
            aria-label="Note"
            onKeyDown={(e) => (e.metaKey || e.ctrlKey) && e.key === "Enter" && body.trim() && add.mutate()}
          />
          <div className="composer__foot">
            <ChatText size={14} className="faint" />
            <span className="faint" style={{ fontSize: "var(--text-sm)" }}>
              Only IT sees notes.
            </span>
            <div className="spacer" />
            <Button size="sm" variant="primary" onClick={() => add.mutate()} disabled={!body.trim()} busy={add.isPending}>
              Add note
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** A titled block of Markdown that can be edited in place. */
export function EditableSection({
  title,
  hint,
  value,
  empty,
  editable,
  onSave,
  tone,
}: {
  title: string;
  hint?: string;
  value: string | null | undefined;
  empty: string;
  editable: boolean;
  onSave: (v: string) => Promise<unknown>;
  tone?: "amber" | "green";
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value ?? "");
  const [busy, setBusy] = useState(false);
  return (
    <section className={`panel section-card ${tone ? `section-card--${tone}` : ""}`}>
      <div className="panel__head">
        <h2>{title}</h2>
        {hint ? <span className="muted" style={{ fontSize: "var(--text-sm)" }}>{hint}</span> : null}
        <div className="spacer" />
        {editable && !editing ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setDraft(value ?? "");
              setEditing(true);
            }}
          >
            {value ? "Edit" : "Write"}
          </Button>
        ) : null}
      </div>
      <div className="panel__body">
        {editing ? (
          <div className="stack" style={{ gap: 8 }}>
            <textarea className="textarea" rows={6} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus aria-label={title} />
            <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
              <Button
                size="sm"
                variant="primary"
                busy={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await onSave(draft);
                    setEditing(false);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Save
              </Button>
            </div>
          </div>
        ) : value ? (
          <Markdown source={value} />
        ) : (
          <p className="faint">{empty}</p>
        )}
      </div>
    </section>
  );
}
