import { ArrowLeft, ArrowsClockwise, BookOpenText, CheckCircle, Plus, X } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { del, get, patch, post, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { dateTime } from "../../lib/format";
import { PROBLEM_STATUS } from "../../lib/itil";
import { Badge, Button, Dialog, ErrorNote, Field, Input, Select, Textarea, useToast } from "../../ui";
import { Markdown } from "../../ui/markdown";
import { PriorityTag, TicketStatus } from "../desk/parts";
import { ActivityFeed, EditableSection } from "./shared";

type Prb = Schemas["ProblemOut"];

function ResolveDialog({ p, open, onOpenChange, openIncidents }: { p: Prb; open: boolean; onOpenChange: (v: boolean) => void; openIncidents: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [fix, setFix] = useState(p.fix ?? "");
  const [closeAll, setCloseAll] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => post<Prb>(`/problems/${p.number}/resolve`, { fix, resolve_incidents: closeAll }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["problem", p.number] });
      qc.invalidateQueries({ queryKey: ["problems"] });
      qc.invalidateQueries({ queryKey: ["tickets"] });
      toast(closeAll && openIncidents ? `${p.ref} resolved with ${openIncidents} incident${openIncidents === 1 ? "" : "s"}` : `${p.ref} resolved`);
      onOpenChange(false);
    },
    onError: (e) => setErr(e instanceof Error ? e.message : "Couldn't resolve it."),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Resolve ${p.ref}`}
      description="Say what fixed it for good."
      footer={
        <>
          {err ? <span className="field__error" style={{ marginRight: "auto" }}>{err}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} busy={m.isPending} disabled={fix.trim().length < 3}>
            <CheckCircle size={15} weight="bold" /> Resolve
          </Button>
        </>
      }
    >
      <div className="stack" style={{ gap: 16 }}>
        <Field label="The fix">{(id) => <Textarea id={id} rows={4} value={fix} onChange={(e) => setFix(e.target.value)} placeholder="Added an index on the ledger table in CHG-214." />}</Field>
        {openIncidents ? (
          <label className="check">
            <input type="checkbox" checked={closeAll} onChange={(e) => setCloseAll(e.target.checked)} />
            Also resolve the {openIncidents} open incident{openIncidents === 1 ? "" : "s"} and email the people who raised them
          </label>
        ) : null}
      </div>
    </Dialog>
  );
}

export default function ProblemPage() {
  const { number: raw } = useParams();
  const number = Number(raw);
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const { can } = useSession();
  const agent = can("agent");
  const [resolving, setResolving] = useState(false);
  const [linkNum, setLinkNum] = useState("");
  const p = useQuery({ queryKey: ["problem", number], queryFn: () => get<Prb>(`/problems/${number}`) });
  const incidents = useQuery({ queryKey: ["problem", number, "incidents"], queryFn: () => get<Schemas["IncidentRow"][]>(`/problems/${number}/incidents`) });
  const activity = useQuery({ queryKey: ["problem", number, "activity"], queryFn: () => get<Schemas["ActivityOut"][]>(`/problems/${number}/activity`) });
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups") });
  const agents = useQuery({ queryKey: ["users", "agents-only"], queryFn: () => get<Page<Schemas["UserOut"]>>("/users", { role: "agent", limit: 200 }) });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["problem", number] });
    qc.invalidateQueries({ queryKey: ["problems"] });
  };
  const update = useMutation({
    mutationFn: (body: Record<string, unknown>) => patch<Prb>(`/problems/${number}`, body),
    onSuccess: refresh,
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't save that.", "error"),
  });
  const link = useMutation({
    mutationFn: (n: number) => post(`/problems/${number}/incidents`, { ticket_numbers: [n] }),
    onSuccess: () => {
      setLinkNum("");
      refresh();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't link it.", "error"),
  });
  const unlink = useMutation({ mutationFn: (n: number) => del(`/problems/${number}/incidents/${n}`), onSuccess: refresh });
  const publish = useMutation({
    mutationFn: () => post<Prb>(`/problems/${number}/publish-workaround`),
    onSuccess: (d) => {
      refresh();
      toast("Workaround saved as a draft article");
      nav(`/kb/${d.kb_article_id}/edit`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't publish it.", "error"),
  });

  if (p.error) return <div className="page"><ErrorNote error={p.error} /></div>;
  if (!p.data) return <div className="page" />;
  const d = p.data;
  const open = ["new", "investigating", "known_error"].includes(d.status);
  const editable = agent && d.status !== "closed";
  const openIncidents = incidents.data?.filter((t) => !["resolved", "closed"].includes(t.status)).length ?? 0;

  return (
    <div className="page page--wide">
      <div className="crumbs">
        <Link to="/problems" className="crumbs__back">
          <ArrowLeft size={14} /> Problems
        </Link>
      </div>
      <header className="ticket-head">
        <div style={{ minWidth: 0 }}>
          <div className="ticket-head__meta">
            <span className="mono">{d.ref}</span>
            <PriorityTag priority={d.priority} long />
            <Badge tone={PROBLEM_STATUS[d.status].tone} dot>
              {PROBLEM_STATUS[d.status].label}
            </Badge>
          </div>
          <h1 className="ticket-head__title">{d.title}</h1>
        </div>
        {agent && open ? (
          <div className="row" style={{ gap: 8, flex: "none" }}>
            <Button variant="ghost" onClick={() => nav(`/changes/new?problem=${d.number}`)}>
              <ArrowsClockwise size={15} /> Plan a change
            </Button>
            <Button variant="primary" onClick={() => setResolving(true)}>
              <CheckCircle size={15} weight="bold" /> Resolve
            </Button>
          </div>
        ) : null}
      </header>

      <div className="detail">
        <div className="detail__main stack" style={{ gap: 14 }}>
          {d.description ? (
            <section className="panel">
              <div className="panel__body">
                <Markdown source={d.description} />
              </div>
            </section>
          ) : null}
          <EditableSection
            title="Workaround"
            hint="What people can do until it's fixed"
            value={d.workaround}
            empty="No workaround yet. Once you have one, write it here and mark this a known error."
            editable={editable}
            tone={d.status === "known_error" ? "amber" : undefined}
            onSave={(v) => update.mutateAsync({ workaround: v })}
          />
          {d.workaround && agent ? (
            <div className="row" style={{ gap: 8, marginTop: -6 }}>
              {d.status !== "known_error" && open ? (
                <Button size="sm" onClick={() => update.mutate({ status: "known_error" })}>
                  Mark as a known error
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" onClick={() => publish.mutate()} busy={publish.isPending}>
                <BookOpenText size={14} /> {d.kb_article_id ? "Update the article" : "Put it in the knowledge base"}
              </Button>
            </div>
          ) : null}
          <EditableSection title="Root cause" value={d.root_cause} empty="Not found yet." editable={editable} onSave={(v) => update.mutateAsync({ root_cause: v })} />
          {d.fix || !open ? <EditableSection title="Fix" value={d.fix} empty="No fix recorded." editable={editable} tone="green" onSave={(v) => update.mutateAsync({ fix: v })} /> : null}

          <section className="panel">
            <div className="panel__head">
              <h2>Incidents</h2>
              <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
                {incidents.data?.length ?? 0} linked, {openIncidents} open
              </span>
              <div className="spacer" />
              {agent && open ? (
                <form
                  className="row"
                  style={{ gap: 6 }}
                  onSubmit={(e) => {
                    e.preventDefault();
                    const n = Number(linkNum.toUpperCase().replace(/^INC-/, ""));
                    if (n) link.mutate(n);
                  }}
                >
                  <Input value={linkNum} onChange={(e) => setLinkNum(e.target.value)} placeholder="INC-1004" style={{ height: 28, width: 120 }} aria-label="Incident number" />
                  <Button size="sm" type="submit">
                    <Plus size={13} /> Link
                  </Button>
                </form>
              ) : null}
            </div>
            {incidents.data?.length ? (
              <ul className="up-next">
                {incidents.data.map((t) => (
                  <li key={t.id} className="row-with-act">
                    <Link to={`/desk/${t.number}`} style={{ gridTemplateColumns: "40px minmax(0,1fr) auto auto" }}>
                      <PriorityTag priority={t.priority} />
                      <span className="up-next__title">{t.title}</span>
                      <span className="faint up-next__who">
                        {t.requester.name} · <span className="mono">{t.ref}</span>
                      </span>
                      <TicketStatus status={t.status} />
                    </Link>
                    {agent && open ? (
                      <button className="mini-list__act" onClick={() => unlink.mutate(t.number)} aria-label={`Unlink ${t.ref}`}>
                        <X size={13} />
                      </button>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <div className="panel__body muted">No incidents linked.</div>
            )}
          </section>

          <h2 className="section-title">Activity</h2>
          <ActivityFeed
            items={activity.data ?? []}
            entity="problem"
            postTo={`/problems/${number}/notes`}
            canNote={agent}
            queryKey={["problem", number, "activity"]}
          />
        </div>

        <aside className="detail__side">
          <section className="panel side-card props">
            <div className="prop">
              <span className="prop__label">Status</span>
              <Select value={d.status} disabled={!editable || d.status === "resolved"} onChange={(e) => (e.target.value === "resolved" ? setResolving(true) : update.mutate({ status: e.target.value }))} aria-label="Status">
                {Object.entries(PROBLEM_STATUS).map(([k, s]) => (
                  <option key={k} value={k}>
                    {s.label}
                  </option>
                ))}
              </Select>
            </div>
            <div className="prop">
              <span className="prop__label">Priority</span>
              <Select value={d.priority} disabled={!editable} onChange={(e) => update.mutate({ priority: e.target.value })} aria-label="Priority">
                <option value="p1">P1 · Critical</option>
                <option value="p2">P2 · High</option>
                <option value="p3">P3 · Medium</option>
                <option value="p4">P4 · Low</option>
              </Select>
            </div>
            <div className="prop">
              <span className="prop__label">Owner</span>
              <Select value={d.assignee?.id ?? ""} disabled={!editable} onChange={(e) => update.mutate({ assignee_id: e.target.value ? Number(e.target.value) : null })} aria-label="Owner">
                <option value="">Nobody</option>
                {agents.data?.items.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}
                  </option>
                ))}
              </Select>
            </div>
            <div className="prop">
              <span className="prop__label">Group</span>
              <Select value={d.group?.id ?? ""} disabled={!editable} onChange={(e) => update.mutate({ group_id: e.target.value ? Number(e.target.value) : null })} aria-label="Group">
                <option value="">No group</option>
                {groups.data?.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </Select>
            </div>
            {d.ci ? (
              <div className="prop">
                <span className="prop__label">Item</span>
                <Link to={`/items/${d.ci.id}?tab=impact`} className="prop__static" style={{ color: "var(--ink)", fontWeight: 500 }}>
                  {d.ci.name}
                </Link>
              </div>
            ) : null}
          </section>
          <div className="faint record-line">
            Opened {dateTime(d.created_at)}
            {d.resolved_at ? ` · resolved ${dateTime(d.resolved_at)}` : ""}
          </div>
        </aside>
      </div>
      <ResolveDialog p={d} open={resolving} onOpenChange={setResolving} openIncidents={openIncidents} />
    </div>
  );
}
