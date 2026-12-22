import {
  ArrowsClockwise,
  ArrowsMerge,
  Bug,
  Envelope,
  FileText,
  Flag,
  LockSimple,
  Lightning,
  Paperclip,
  Sparkle,
  UserSwitch,
  X,
} from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { post, upload, type Schemas } from "../../api/client";
import { ago, dateTime } from "../../lib/format";
import { PRIORITY, RESOLUTION, slaState, TICKET_STATUS } from "../../lib/desk";
import { Avatar, Badge, Button, Select, Tip, useToast } from "../../ui";
import { Markdown } from "../../ui/markdown";

export type Ticket = Schemas["TicketOut"];
export type TicketRow = Schemas["TicketRow"];
export type TicketEvent = Schemas["EventOut"];

export function PriorityTag({ priority, long }: { priority: string; long?: boolean }) {
  const p = PRIORITY[priority] ?? { label: priority.toUpperCase(), long: priority };
  return (
    <Tip label={`Priority ${p.label}: ${p.long}`}>
      <span className={`pri pri--${priority}`}>{long ? `${p.label} · ${p.long}` : p.label}</span>
    </Tip>
  );
}

export function TicketStatus({ status, forRequester }: { status: string; forRequester?: boolean }) {
  const s = TICKET_STATUS[status] ?? { label: status, tone: "neutral" as const };
  return (
    <Badge tone={s.tone} dot>
      {forRequester && s.short ? s.short : s.label}
    </Badge>
  );
}

export function Sla({ t }: { t: Parameters<typeof slaState>[0] }) {
  const s = slaState(t);
  if (s.tone === "none") return <span className="faint">—</span>;
  return (
    <Tip label={t.resolve_due_at ? `Resolve by ${dateTime(t.resolve_due_at)}` : "No target"}>
      <span className={`sla sla--${s.tone}`}>
        <span className="sla__dot" />
        {s.text}
      </span>
    </Tip>
  );
}

function FileChip({ a }: { a: Schemas["AttachmentOut"] }) {
  const kb = a.size < 1024 * 1024 ? `${Math.max(1, Math.round(a.size / 1024))} KB` : `${(a.size / 1048576).toFixed(1)} MB`;
  return (
    <a className="file-chip" href={`/api/v1/attachments/${a.id}`} target="_blank" rel="noreferrer">
      <FileText size={14} />
      <span className="file-chip__name">{a.filename}</span>
      <span className="faint">{kb}</span>
    </a>
  );
}

const STATUS_WORD = (s: string) => (TICKET_STATUS[s]?.label ?? s).toLowerCase();

function eventLine(e: TicketEvent, requesterView: boolean): { icon: React.ReactNode; text: React.ReactNode } | null {
  const who = e.author?.name ?? "Backroom";
  const d = (e.data ?? {}) as Record<string, unknown>;
  switch (e.kind) {
    case "status": {
      const to = String(d.to ?? "");
      if (to === "resolved")
        return {
          icon: <Flag size={13} weight="fill" />,
          text: (
            <>
              <b>{who}</b> resolved this{d.resolution_code ? ` as ${RESOLUTION[String(d.resolution_code)]?.toLowerCase()}` : ""}
            </>
          ),
        };
      if (to === "open" && d.from === "resolved")
        return { icon: <ArrowsClockwise size={13} />, text: <><b>{who}</b> reopened this</> };
      // "new" to "open" happens by itself when someone takes the ticket; the assignment line already says so
      if (d.from === "new" && to === "open") return null;
      if (requesterView && (to === "open" || to === "new")) return null;
      return { icon: <ArrowsClockwise size={13} />, text: <><b>{who}</b> set it to {STATUS_WORD(to)}</> };
    }
    case "assignment":
      return {
        icon: <UserSwitch size={13} />,
        text: d.assignee && e.author && d.assignee_id === e.author.id ? (
          <>
            <b>{who}</b> took it{d.group ? <> for {String(d.group)}</> : null}
          </>
        ) : d.assignee ? (
          <>
            <b>{who}</b> assigned it to <b>{String(d.assignee)}</b>
            {d.group ? <> in {String(d.group)}</> : null}
          </>
        ) : d.group ? (
          <>
            <b>{who}</b> moved it to <b>{String(d.group)}</b>
          </>
        ) : (
          <>
            <b>{who}</b> unassigned it
          </>
        ),
      };
    case "priority":
      return {
        icon: <Flag size={13} />,
        text: (
          <>
            <b>{who}</b> changed priority from {PRIORITY[String(d.from)]?.label} to {PRIORITY[String(d.to)]?.label}
          </>
        ),
      };
    case "system":
      if (d.problem)
        return requesterView
          ? null
          : { icon: <Bug size={13} />, text: <><b>{who}</b> linked it to {String(d.problem)}: {String(d.title ?? "")}</> };
      if (d.merged_from) return { icon: <ArrowsMerge size={13} />, text: <><b>{who}</b> merged in {String(d.merged_from)}: {String(d.title ?? "")}</> };
      if (d.merged_into) return { icon: <ArrowsMerge size={13} />, text: <>Merged into {String(d.merged_into)}</> };
      if (Array.isArray(d.rules)) {
        if (requesterView) return null;
        const ran = d.rules as { name: string; changes: string[] }[];
        return {
          icon: <Lightning size={13} />,
          text: (
            <>
              Routed by {ran.length === 1 ? "the rule" : "the rules"} <b>{ran.map((r) => r.name).join(", ")}</b>
            </>
          ),
        };
      }
      if (d.created)
        return {
          icon: d.via === "email" ? <Envelope size={13} /> : <Sparkle size={13} />,
          text: d.via === "email" ? <>Raised by email</> : d.via === "agent" && !requesterView ? <><b>{who}</b> logged this</> : <>Raised {d.via === "portal" ? "in the portal" : d.via === "api" ? "through the API" : ""}</>,
        };
      return null;
    default:
      return null;
  }
}

/** The conversation: the opening description, replies, internal notes and the small events between them. */
export function Thread({ ticket, events, requesterView }: { ticket: Ticket; events: TicketEvent[]; requesterView?: boolean }) {
  return (
    <ol className="thread">
      <li className="msg msg--opening">
        <Avatar name={ticket.requester.name} />
        <div className="msg__card">
          <div className="msg__head">
            <b>{ticket.requester.name}</b>
            <Tip label={dateTime(ticket.created_at)}>
              <span className="faint">{ago(ticket.created_at)}</span>
            </Tip>
          </div>
          {ticket.description ? <Markdown source={ticket.description} /> : <p className="faint">No details given.</p>}
          {Object.keys(ticket.form_answers ?? {}).length && ticket.catalogue_item ? (
            <div className="faint" style={{ fontSize: "var(--text-sm)", marginTop: 6 }}>
              Requested through {ticket.catalogue_item.name}
            </div>
          ) : null}
        </div>
      </li>
      {events.map((e) => {
        if (e.kind === "reply" || e.kind === "note" || e.kind === "email") {
          const fromIt = e.author && e.author.id !== ticket.requester.id;
          return (
            <li key={e.id} className={`msg ${e.kind === "note" ? "msg--note" : ""} ${fromIt ? "msg--it" : ""}`}>
              {e.author ? <Avatar name={e.author.name} /> : <span className="avatar avatar--rule" aria-hidden><Lightning size={14} weight="fill" /></span>}
              <div className="msg__card">
                <div className="msg__head">
                  <b>{e.author?.name ?? "Routing rule"}</b>
                  {e.kind === "note" ? (
                    <span className="msg__tag">
                      <LockSimple size={12} weight="bold" /> Internal note
                    </span>
                  ) : (e.data as Record<string, unknown>)?.via === "email" ? (
                    <span className="msg__tag msg__tag--plain">
                      <Envelope size={12} /> by email
                    </span>
                  ) : null}
                  <Tip label={dateTime(e.created_at)}>
                    <span className="faint">{ago(e.created_at)}</span>
                  </Tip>
                </div>
                <Markdown source={e.body ?? ""} />
                {e.attachments?.length ? (
                  <div className="files">
                    {e.attachments.map((a) => (
                      <FileChip key={a.id} a={a} />
                    ))}
                  </div>
                ) : null}
              </div>
            </li>
          );
        }
        const line = eventLine(e, !!requesterView);
        if (!line) return null;
        return (
          <li key={e.id} className="ev">
            <span className="ev__icon">{line.icon}</span>
            <span>{line.text}</span>
            <span className="faint"> · {ago(e.created_at)}</span>
          </li>
        );
      })}
      {ticket.resolution_note && ticket.status !== "open" && ticket.status !== "new" ? (
        <li className="resolution">
          <div className="resolution__label">
            <Flag size={13} weight="fill" /> {RESOLUTION[ticket.resolution_code ?? ""] ?? "Resolved"}
          </div>
          <Markdown source={ticket.resolution_note} />
        </li>
      ) : null}
    </ol>
  );
}

/** Reply box. Agents can switch to an internal note and set the status in the same step. */
export function Composer({
  ticket,
  agent,
  onSent,
}: {
  ticket: Ticket;
  agent?: boolean;
  onSent?: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [mode, setMode] = useState<"reply" | "note">("reply");
  const [body, setBody] = useState("");
  const [then, setThen] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const first = ticket.requester.name.split(" ")[0];
  const closed = ticket.status === "closed";

  const send = async () => {
    if (!body.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const ev = await post<TicketEvent>(`/tickets/${ticket.number}/events`, {
        body: body.trim(),
        public: mode === "reply",
        status: then || undefined,
      });
      for (const f of files) await upload(`/tickets/${ticket.number}/attachments?event_id=${ev.id}`, f);
      setBody("");
      setFiles([]);
      setThen("");
      qc.invalidateQueries({ queryKey: ["ticket", ticket.number] });
      qc.invalidateQueries({ queryKey: ["events", ticket.number] });
      qc.invalidateQueries({ queryKey: ["tickets"] });
      toast(mode === "note" ? "Note added" : agent ? `Sent to ${first}` : "Sent");
      onSent?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't send that.");
    } finally {
      setBusy(false);
    }
  };

  if (closed)
    return <div className="composer composer--closed">This ticket is closed. {agent ? "" : "Raise a new one if you still need help."}</div>;

  return (
    <div className={`composer ${mode === "note" ? "composer--note" : ""}`}>
      {agent ? (
        <div className="composer__tabs" role="tablist">
          <button role="tab" aria-selected={mode === "reply"} className={mode === "reply" ? "is-on" : ""} onClick={() => setMode("reply")}>
            Reply to {first}
          </button>
          <button role="tab" aria-selected={mode === "note"} className={mode === "note" ? "is-on" : ""} onClick={() => setMode("note")}>
            <LockSimple size={12} weight="bold" /> Internal note
          </button>
        </div>
      ) : null}
      <textarea
        className="composer__input"
        value={body}
        onChange={(e) => setBody(e.target.value)}
        placeholder={mode === "note" ? "Only IT can see this." : agent ? `Write to ${first}. Markdown works.` : "Add a reply or more detail"}
        rows={4}
        onKeyDown={(e) => {
          if ((e.metaKey || e.ctrlKey) && e.key === "Enter") send();
        }}
        aria-label={mode === "note" ? "Internal note" : "Reply"}
      />
      {files.length ? (
        <div className="files" style={{ padding: "0 12px 8px" }}>
          {files.map((f, i) => (
            <span key={i} className="file-chip">
              <Paperclip size={13} /> <span className="file-chip__name">{f.name}</span>
              <button className="file-chip__x" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}>
                <X size={11} />
              </button>
            </span>
          ))}
        </div>
      ) : null}
      {error ? <div className="field__error" style={{ padding: "0 12px 8px" }}>{error}</div> : null}
      <div className="composer__foot">
        <input
          ref={fileRef}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            setFiles([...files, ...Array.from(e.target.files ?? [])]);
            e.target.value = "";
          }}
        />
        <Button variant="ghost" size="sm" onClick={() => fileRef.current?.click()}>
          <Paperclip size={14} /> Attach
        </Button>
        <div className="spacer" />
        {agent ? (
          <label className="row faint" style={{ fontSize: "var(--text-sm)", gap: 6 }}>
            then
            <Select value={then} onChange={(e) => setThen(e.target.value)} style={{ height: 28, width: 190 }} aria-label="Status after sending">
              <option value="">keep as {STATUS_WORD(ticket.status)}</option>
              {ticket.status !== "waiting_on_requester" ? <option value="waiting_on_requester">wait on {first}</option> : null}
              {ticket.status !== "waiting_on_vendor" ? <option value="waiting_on_vendor">wait on a supplier</option> : null}
              {ticket.status !== "open" ? <option value="open">set open</option> : null}
              {mode === "reply" && ticket.status !== "resolved" ? <option value="resolved">resolve with this</option> : null}
            </Select>
          </label>
        ) : null}
        <Button variant="primary" size="sm" onClick={send} disabled={busy || !body.trim()}>
          {mode === "note" ? "Add note" : "Send"}
        </Button>
      </div>
    </div>
  );
}
