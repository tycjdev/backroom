import { ArrowLeft, ArrowsMerge, BookOpenText, Bug, CheckCircle, Desktop, HandGrabbing, Link as LinkIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { get, patch, post, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { LEVEL, RESOLUTION, slaState, TICKET_STATUS } from "../../lib/desk";
import { dateTime } from "../../lib/format";
import { TYPE_LABEL } from "../../lib/labels";
import { Avatar, Button, Dialog, ErrorNote, Field, Input, Select, Textarea, Tip, useToast } from "../../ui";
import { Markdown } from "../../ui/markdown";
import { Composer, PriorityTag, Thread, TicketStatus, type Ticket, type TicketEvent } from "./parts";

type User = Schemas["UserOut"];

function useAgents() {
  return useQuery({
    queryKey: ["agents"],
    queryFn: async () => {
      const [a, b] = await Promise.all([
        get<Page<User>>("/users", { role: "agent", limit: 200 }),
        get<Page<User>>("/users", { role: "admin", limit: 200 }),
      ]);
      const seen = new Map<number, User>();
      for (const u of [...a.items, ...b.items]) seen.set(u.id, u);
      return [...seen.values()].sort((x, y) => x.name.localeCompare(y.name));
    },
    staleTime: 60_000,
  });
}

function SlaCard({ t }: { t: Ticket }) {
  const s = slaState(t);
  const start = new Date(t.created_at).getTime();
  const due = t.resolve_due_at ? new Date(t.resolve_due_at).getTime() : null;
  const end = t.resolved_at ? new Date(t.resolved_at).getTime() : t.sla_paused_at ? new Date(t.sla_paused_at).getTime() : Date.now();
  const pct = due ? Math.min(100, Math.max(2, ((end - start) / (due - start)) * 100)) : 0;
  const responded = t.first_response_at;
  return (
    <section className="panel side-card">
      <div className="side-card__label">Targets</div>
      {due ? (
        <>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span style={{ fontWeight: 500 }}>Resolve</span>
            <span className={`sla sla--${s.tone}`}>
              <span className="sla__dot" />
              {s.text}
            </span>
          </div>
          <div className={`sla-bar sla-bar--${s.tone}`} aria-hidden>
            <span style={{ width: `${pct}%` }} />
          </div>
          <div className="faint" style={{ fontSize: "var(--text-sm)" }}>
            By {dateTime(t.resolve_due_at)}
          </div>
          <div className="row" style={{ justifyContent: "space-between", marginTop: 12 }}>
            <span style={{ fontWeight: 500 }}>First response</span>
            {responded ? (
              <span className={`sla sla--${t.response_breached ? "late" : "done"}`}>
                <span className="sla__dot" />
                {t.response_breached ? "Late" : "On time"}
              </span>
            ) : (
              <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
                by {new Date(t.response_due_at ?? "").toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}
              </span>
            )}
          </div>
        </>
      ) : (
        <div className="muted">No target set for this kind of ticket.</div>
      )}
    </section>
  );
}

function ResolveDialog({ t, open, onOpenChange }: { t: Ticket; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [code, setCode] = useState(t.ticket_type === "request" ? "fulfilled" : "fixed");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => patch<Ticket>(`/tickets/${t.number}`, { status: "resolved", resolution_code: code, resolution_note: note.trim() || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ticket", t.number] });
      qc.invalidateQueries({ queryKey: ["events", t.number] });
      qc.invalidateQueries({ queryKey: ["tickets"] });
      toast(`${t.ref} resolved. ${t.requester.name.split(" ")[0]} has been told.`);
      onOpenChange(false);
    },
    onError: (e) => setErr(e instanceof Error ? e.message : "Couldn't resolve it."),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Resolve ${t.ref}`}
      description={`${t.requester.name} gets an email with what you write here. If they reply, it reopens.`}
      footer={
        <>
          {err ? <span className="field__error" style={{ marginRight: "auto" }}>{err}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} busy={m.isPending}>
            <CheckCircle size={15} weight="bold" /> Resolve
          </Button>
        </>
      }
    >
      <div className="stack" style={{ gap: 16 }}>
        <Field label="Outcome">
          {(id) => (
            <Select id={id} value={code} onChange={(e) => setCode(e.target.value)}>
              {Object.entries(RESOLUTION)
                .filter(([k]) => k !== "duplicate")
                .map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
            </Select>
          )}
        </Field>
        <Field label="What you did" hint="Plain words help the next person who hits this.">
          {(id) => <Textarea id={id} rows={4} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Replaced the charger. The old one had a frayed cable." />}
        </Field>
      </div>
    </Dialog>
  );
}

function MergeDialog({ t, open, onOpenChange }: { t: Ticket; open: boolean; onOpenChange: (v: boolean) => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [into, setInto] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const num = Number(into.toUpperCase().replace(/^(INC|REQ)-/, "").replace("#", ""));
  const m = useMutation({
    mutationFn: () => post<Ticket>(`/tickets/${t.number}/merge`, { into: num }),
    onSuccess: (dst) => {
      qc.invalidateQueries({ queryKey: ["tickets"] });
      onOpenChange(false);
      nav(`/desk/${dst.number}`);
    },
    onError: (e) => setErr(e instanceof Error ? e.message : "Couldn't merge."),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Merge ${t.ref} into another ticket`}
      description="Use this when two people reported the same thing. This one closes as a duplicate and its details move across as a note."
      footer={
        <>
          {err ? <span className="field__error" style={{ marginRight: "auto" }}>{err}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} busy={m.isPending} disabled={!num}>
            Merge
          </Button>
        </>
      }
    >
      <Field label="Ticket to keep">{(id) => <Input id={id} value={into} onChange={(e) => setInto(e.target.value)} placeholder="INC-1042" autoFocus />}</Field>
    </Dialog>
  );
}

function Prop({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="prop">
      <span className="prop__label">{label}</span>
      <div className="prop__value">{children}</div>
    </div>
  );
}

export default function TicketPage() {
  const { number: raw } = useParams();
  const number = Number(raw);
  const qc = useQueryClient();
  const toast = useToast();
  const { me, can } = useSession();
  const agent = can("agent");
  const [resolving, setResolving] = useState(false);
  const [merging, setMerging] = useState(false);
  const ticket = useQuery({ queryKey: ["ticket", number], queryFn: () => get<Ticket>(`/tickets/${number}`) });
  const events = useQuery({ queryKey: ["events", number], queryFn: () => get<TicketEvent[]>(`/tickets/${number}/events`), refetchInterval: 30_000 });
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups") });
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => get<Schemas["CategoryOut"][]>("/categories") });
  const agents = useAgents();
  const t = ticket.data;
  const devices = useQuery({
    queryKey: ["items", { owner: t?.requester.id }],
    queryFn: () => get<Page<Schemas["CIOut"]>>("/items", { owner_id: t!.requester.id, kind: "hardware", limit: 6 }),
    enabled: !!t,
  });
  const articles = useQuery({
    queryKey: ["ticket-articles", number],
    queryFn: () => get<Schemas["Ref"][]>(`/tickets/${number}/articles`),
  });
  const suggest = useQuery({
    queryKey: ["kb-suggest", t?.title],
    queryFn: () => get<Schemas["ArticleRow"][]>("/kb/suggest", { q: `${t!.title} ${t!.description.slice(0, 200)}` }),
    enabled: !!t && agent && t.status !== "closed",
    staleTime: 300_000,
  });

  const update = useMutation({
    mutationFn: (body: Record<string, unknown>) => patch<Ticket>(`/tickets/${number}`, body),
    onSuccess: (next) => {
      qc.setQueryData(["ticket", number], next);
      qc.invalidateQueries({ queryKey: ["events", number] });
      qc.invalidateQueries({ queryKey: ["tickets"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't save that.", "error"),
  });
  const nav = useNavigate();
  const startProblem = useMutation({
    mutationFn: () => post<Schemas["ProblemOut"]>(`/tickets/${number}/problem`),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["ticket", number] });
      toast(`${p.ref} opened and linked`);
      nav(`/problems/${p.number}`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't start it.", "error"),
  });
  const linkArticle = useMutation({
    mutationFn: (id: number) => post(`/tickets/${number}/articles`, { article_id: id }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ticket-articles", number] }),
  });

  if (ticket.error) return <div className="page"><ErrorNote error={ticket.error} /></div>;
  if (!t) return <div className="page"><div className="skeleton" style={{ height: 28, width: 360 }} /></div>;

  const groupMembers = t.group ? groups.data?.find((g) => g.id === t.group!.id)?.members : undefined;
  const assignable = (agents.data ?? []).filter((u) => !groupMembers || groupMembers.some((m) => m.id === u.id));
  const editable = agent && t.status !== "closed";
  const linked = new Set(articles.data?.map((a) => a.id));

  return (
    <div className="page page--wide">
      <div className="crumbs">
        <Link to="/desk" className="crumbs__back">
          <ArrowLeft size={14} /> Service desk
        </Link>
      </div>
      <header className="ticket-head">
        <div style={{ minWidth: 0 }}>
          <div className="ticket-head__meta">
            <span className="mono">{t.ref}</span>
            <PriorityTag priority={t.priority} long />
            <TicketStatus status={t.status} />
            {t.merged_into_id ? <span className="faint">Merged</span> : null}
          </div>
          <h1 className="ticket-head__title">{t.title}</h1>
        </div>
        {editable ? (
          <div className="row" style={{ gap: 8, flex: "none" }}>
            {t.assignee?.id !== me.id ? (
              <Button
                onClick={() =>
                  update.mutate(
                    { assignee_id: me.id, ...(groupMembers && !groupMembers.some((m) => m.id === me.id) ? { group_id: null } : {}) },
                    { onSuccess: () => toast(`${t.ref} is yours`) },
                  )
                }
              >
                <HandGrabbing size={15} /> Take it
              </Button>
            ) : null}
            <Button variant="ghost" onClick={() => setMerging(true)}>
              <ArrowsMerge size={15} /> Merge
            </Button>
            {t.ticket_type === "incident" && !t.problem ? (
              <Button variant="ghost" onClick={() => startProblem.mutate()} busy={startProblem.isPending}>
                <Bug size={15} /> Start a problem
              </Button>
            ) : null}
            {t.status !== "resolved" ? (
              <Button variant="primary" onClick={() => setResolving(true)}>
                <CheckCircle size={15} weight="bold" /> Resolve
              </Button>
            ) : (
              <Button onClick={() => update.mutate({ status: "closed" })}>Close</Button>
            )}
          </div>
        ) : null}
      </header>

      {t.problem ? (
        <div className={`problem-banner ${t.problem.status === "known_error" ? "is-known" : ""}`}>
          <div className="problem-banner__head">
            <Bug size={15} weight="fill" />
            <span>
              {t.problem.status === "known_error" ? "Known error" : "Linked to a problem"}:{" "}
              <Link to={`/problems/${t.problem.number}`}>
                <span className="mono">{t.problem.ref}</span> {t.problem.title}
              </Link>
            </span>
          </div>
          {t.problem.workaround ? (
            <div className="problem-banner__body">
              <span className="problem-banner__label">Workaround</span>
              <Markdown source={t.problem.workaround} />
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="detail">
        <div className="detail__main">
          {events.error ? <ErrorNote error={events.error} /> : null}
          <Thread ticket={t} events={events.data ?? []} />
          {agent || t.requester.id === me.id ? <Composer ticket={t} agent={agent} /> : null}
        </div>

        <aside className="detail__side">
          <SlaCard t={t} />
          <section className="panel side-card props">
            <Prop label="Status">
              <Select
                value={t.status}
                disabled={!editable}
                onChange={(e) => (e.target.value === "resolved" ? setResolving(true) : update.mutate({ status: e.target.value }))}
                aria-label="Status"
              >
                {Object.entries(TICKET_STATUS).map(([k, s]) => (
                  <option key={k} value={k}>
                    {s.label}
                  </option>
                ))}
              </Select>
            </Prop>
            <Prop label="Group">
              <Select
                value={t.group?.id ?? ""}
                disabled={!editable}
                onChange={(e) => update.mutate({ group_id: e.target.value ? Number(e.target.value) : null })}
                aria-label="Group"
              >
                <option value="">No group</option>
                {groups.data?.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </Select>
            </Prop>
            <Prop label="Owner">
              <Select
                value={t.assignee?.id ?? ""}
                disabled={!editable}
                onChange={(e) => update.mutate({ assignee_id: e.target.value ? Number(e.target.value) : null })}
                aria-label="Owner"
              >
                <option value="">Nobody</option>
                {assignable.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.id === me.id ? `${u.name} (you)` : u.name}
                  </option>
                ))}
              </Select>
            </Prop>
            <div className="props__pair">
              <Prop label="Impact">
                <Select value={t.impact} disabled={!editable} onChange={(e) => update.mutate({ impact: Number(e.target.value) })} aria-label="Impact">
                  {[1, 2, 3].map((n) => (
                    <option key={n} value={n}>
                      {LEVEL[n]}
                    </option>
                  ))}
                </Select>
              </Prop>
              <Prop label="Urgency">
                <Select value={t.urgency} disabled={!editable} onChange={(e) => update.mutate({ urgency: Number(e.target.value) })} aria-label="Urgency">
                  {[1, 2, 3].map((n) => (
                    <option key={n} value={n}>
                      {LEVEL[n]}
                    </option>
                  ))}
                </Select>
              </Prop>
            </div>
            <Prop label="Category">
              <Select
                value={t.category?.id ?? ""}
                disabled={!editable}
                onChange={(e) => update.mutate({ category_id: e.target.value ? Number(e.target.value) : null })}
                aria-label="Category"
              >
                <option value="">None</option>
                {categories.data
                  ?.filter((c) => c.active || c.id === t.category?.id)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
              </Select>
            </Prop>
            <div className="props__pair">
              <Prop label="Type">
                <Select value={t.ticket_type} disabled={!editable} onChange={(e) => update.mutate({ ticket_type: e.target.value })} aria-label="Type">
                  <option value="incident">Incident</option>
                  <option value="request">Request</option>
                </Select>
              </Prop>
              <Prop label="Came in">
                <span className="prop__static">{t.channel === "email" ? "By email" : t.channel === "portal" ? "Portal" : t.channel === "api" ? "API" : "Logged by IT"}</span>
              </Prop>
            </div>
          </section>

          <section className="panel side-card">
            <div className="side-card__label">Requester</div>
            <div className="row" style={{ gap: 10 }}>
              <Avatar name={t.requester.name} />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 500 }}>{t.requester.name}</div>
                <a className="muted truncate" href={`mailto:${t.requester.email}`} style={{ display: "block", fontSize: "var(--text-sm)" }}>
                  {t.requester.email}
                </a>
              </div>
            </div>
            {t.ci ? (
              <div className="affected">
                <span className="faint">Affected</span>
                <Link to={`/items/${t.ci.id}`} className="row" style={{ gap: 6 }}>
                  <Desktop size={14} /> {t.ci.tag ? `${t.ci.tag} · ` : ""}
                  {t.ci.name}
                </Link>
              </div>
            ) : null}
            {devices.data?.items.length ? (
              <ul className="mini-list">
                {devices.data.items.map((d) => (
                  <li key={d.id}>
                    <Link to={`/items/${d.id}`}>{d.name}</Link>
                    <span className="faint">{d.tag ?? TYPE_LABEL[d.ci_type]}</span>
                    {editable && t.ci?.id !== d.id ? (
                      <Tip label="Mark as the affected device">
                        <button className="mini-list__act" onClick={() => update.mutate({ ci_id: d.id })} aria-label={`Mark ${d.name} as affected`}>
                          <LinkIcon size={13} />
                        </button>
                      </Tip>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}
          </section>

          {agent ? (
            <section className="panel side-card">
              <div className="side-card__label">Knowledge</div>
              {articles.data?.length ? (
                <ul className="mini-list">
                  {articles.data.map((a) => (
                    <li key={a.id}>
                      <BookOpenText size={14} className="faint" />
                      <Link to={`/kb/${a.id}`}>{a.name}</Link>
                    </li>
                  ))}
                </ul>
              ) : null}
              {suggest.data?.filter((a) => !linked.has(a.id)).length ? (
                <>
                  <div className="faint" style={{ fontSize: "var(--text-sm)", margin: "8px 0 4px" }}>
                    Might help
                  </div>
                  <ul className="mini-list">
                    {suggest.data
                      .filter((a) => !linked.has(a.id))
                      .map((a) => (
                        <li key={a.id}>
                          <Link to={`/kb/${a.id}`}>{a.title}</Link>
                          <Tip label="Link to this ticket">
                            <button className="mini-list__act" onClick={() => linkArticle.mutate(a.id)} aria-label={`Link ${a.title}`}>
                              <LinkIcon size={13} />
                            </button>
                          </Tip>
                        </li>
                      ))}
                  </ul>
                </>
              ) : !articles.data?.length ? (
                <div className="muted" style={{ fontSize: "var(--text-sm)" }}>
                  No matching articles. <Link to={`/kb/new?from=${t.number}`}>Write one</Link> once it's fixed.
                </div>
              ) : null}
            </section>
          ) : null}

          <div className="faint record-line">
            Raised {dateTime(t.created_at)} {t.channel === "email" ? "by email" : t.channel === "portal" ? "in the portal" : t.channel === "api" ? "through the API" : "by IT"}
          </div>
        </aside>
      </div>
      <ResolveDialog t={t} open={resolving} onOpenChange={setResolving} />
      <MergeDialog t={t} open={merging} onOpenChange={setMerging} />
    </div>
  );
}
