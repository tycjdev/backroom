import { ArrowLeft, CalendarBlank, CheckCircle, Lightning, PencilSimple, Play, Snowflake, Warning, XCircle } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { get, post, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { ago, dateTime } from "../../lib/format";
import { CHANGE_STATUS, CHANGE_TYPE, RISK, windowText } from "../../lib/itil";
import { TYPE_LABEL } from "../../lib/labels";
import { Avatar, Badge, Button, Dialog, ErrorNote, Field, Textarea, useToast } from "../../ui";
import { Markdown } from "../../ui/markdown";
import { PriorityTag } from "../desk/parts";
import { ActivityFeed } from "./shared";

type Change = Schemas["ChangeOut"];

function SubmitDialog({ c, open, onOpenChange }: { c: Change; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const approvers = useQuery({
    queryKey: ["users", "approvers"],
    queryFn: () => get<Page<Schemas["UserOut"]>>("/users", { role: "approver", limit: 200 }),
    enabled: open,
  });
  const busyIds = new Set([c.created_by?.id, c.assignee?.id]);
  const [picked, setPicked] = useState<number[]>(c.approvals.map((a) => a.approver.id));
  const [err, setErr] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => post<Change>(`/changes/${c.number}/submit`, { approver_ids: picked }),
    onSuccess: (d) => {
      qc.setQueryData(["change", c.number], d);
      qc.invalidateQueries({ queryKey: ["change", c.number] });
      qc.invalidateQueries({ queryKey: ["changes"] });
      toast(d.status === "approved" ? `${c.ref} is approved and on the calendar` : `${c.ref} sent to ${picked.length} approver${picked.length === 1 ? "" : "s"}`);
      onOpenChange(false);
    },
    onError: (e: unknown) => {
      const fe = (e as { fieldErrors?: Record<string, string> }).fieldErrors;
      setErr(fe && Object.keys(fe).length ? Object.values(fe).join(". ") : e instanceof Error ? e.message : "Couldn't send it.");
    },
  });
  const standard = c.change_type === "standard";
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={standard ? `Schedule ${c.ref}` : `Send ${c.ref} for approval`}
      description={
        standard
          ? "Standard changes are approved in advance, so this goes straight onto the calendar."
          : c.change_type === "emergency"
            ? "Emergency changes go ahead once any one approver says yes."
            : "Every approver you pick has to say yes. People working on the change can't approve it."
      }
      footer={
        <>
          {err ? <span className="field__error" style={{ marginRight: "auto" }}>{err}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} busy={m.isPending} disabled={!standard && !picked.length}>
            {standard ? "Schedule it" : "Send"}
          </Button>
        </>
      }
    >
      {standard ? null : (
        <div className="pick-list">
          {approvers.data?.items.map((u) => {
            const blocked = busyIds.has(u.id);
            return (
              <label key={u.id} className={`pick-row ${blocked ? "is-off" : ""}`}>
                <input
                  type="checkbox"
                  disabled={blocked}
                  checked={picked.includes(u.id)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, u.id] : picked.filter((x) => x !== u.id))}
                />
                <Avatar name={u.name} size="sm" />
                <span style={{ flex: 1 }}>
                  <span style={{ fontWeight: 500 }}>{u.name}</span>
                  <span className="faint" style={{ display: "block", fontSize: "var(--text-sm)" }}>
                    {blocked ? "Working on this change" : u.title ?? u.email}
                  </span>
                </span>
              </label>
            );
          })}
          {approvers.data && !approvers.data.items.length ? <p className="muted">Nobody has the approver role yet. Give it to someone under People.</p> : null}
        </div>
      )}
    </Dialog>
  );
}

function DecideBox({ c }: { c: Change }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [comment, setComment] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: (decision: string) => post<Change>(`/changes/${c.number}/decide`, { decision, comment: comment || null }),
    onSuccess: (d, decision) => {
      qc.setQueryData(["change", c.number], d);
      qc.invalidateQueries({ queryKey: ["change", c.number] });
      qc.invalidateQueries({ queryKey: ["approvals"] });
      toast(decision === "approved" ? "Approved" : "Rejected");
    },
    onError: (e) => setErr(e instanceof Error ? e.message : "Couldn't record that."),
  });
  return (
    <div className="decide">
      <div style={{ fontWeight: 600 }}>Your decision</div>
      <Textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Comment, needed if you reject" aria-label="Comment" />
      {err ? <div className="field__error">{err}</div> : null}
      <div className="row" style={{ gap: 8 }}>
        <Button variant="primary" size="sm" onClick={() => m.mutate("approved")} busy={m.isPending && m.variables === "approved"}>
          <CheckCircle size={14} weight="bold" /> Approve
        </Button>
        <Button size="sm" className="btn--danger" onClick={() => m.mutate("rejected")} busy={m.isPending && m.variables === "rejected"}>
          <XCircle size={14} /> Reject
        </Button>
      </div>
    </div>
  );
}

function FinishDialog({ c, open, onOpenChange }: { c: Change; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [outcome, setOutcome] = useState("completed");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => post<Change>(`/changes/${c.number}/finish`, { outcome, note: note || null }),
    onSuccess: (d) => {
      qc.setQueryData(["change", c.number], d);
      qc.invalidateQueries({ queryKey: ["change", c.number] });
      qc.invalidateQueries({ queryKey: ["changes"] });
      onOpenChange(false);
    },
    onError: (e) => setErr(e instanceof Error ? e.message : "Couldn't save that."),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`How did ${c.ref} go?`}
      footer={
        <>
          {err ? <span className="field__error" style={{ marginRight: "auto" }}>{err}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} busy={m.isPending}>
            Save outcome
          </Button>
        </>
      }
    >
      <div className="stack" style={{ gap: 14 }}>
        <div className="choices">
          {[
            ["completed", "It worked", "The checks passed."],
            ["failed", "It didn't work", "Say what happened and whether you backed it out."],
          ].map(([k, label, sub]) => (
            <button key={k} className={`choice ${outcome === k ? "is-on" : ""}`} onClick={() => setOutcome(k)}>
              <span className="choice__dot" />
              <span>
                <span className="choice__label">{label}</span>
                <span className="choice__sub">{sub}</span>
              </span>
            </button>
          ))}
        </div>
        <Field label={outcome === "failed" ? "What happened" : "Notes (optional)"}>{(id) => <Textarea id={id} rows={3} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      </div>
    </Dialog>
  );
}

function CancelDialog({ c, open, onOpenChange }: { c: Change; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const m = useMutation({
    mutationFn: () => post<Change>(`/changes/${c.number}/cancel`, { note: note || null }),
    onSuccess: (d) => {
      qc.setQueryData(["change", c.number], d);
      qc.invalidateQueries({ queryKey: ["change", c.number] });
      qc.invalidateQueries({ queryKey: ["changes"] });
      onOpenChange(false);
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Cancel ${c.ref}?`}
      description="It comes off the calendar and approvers stop seeing it. You can't undo this, but you can plan it again."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Keep it
          </Button>
          <Button className="btn--danger" onClick={() => m.mutate()} busy={m.isPending}>
            Cancel change
          </Button>
        </>
      }
    >
      <Field label="Why (optional)">{(id) => <Textarea id={id} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
    </Dialog>
  );
}

function Section({ title, body, empty }: { title: string; body: string; empty?: string }) {
  if (!body.trim() && !empty) return null;
  return (
    <section className="panel">
      <div className="panel__head">
        <h2>{title}</h2>
      </div>
      <div className="panel__body">{body.trim() ? <Markdown source={body} /> : <p className="faint">{empty}</p>}</div>
    </section>
  );
}

export default function ChangePage() {
  const { number: raw } = useParams();
  const number = Number(raw);
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const { me, can } = useSession();
  const agent = can("agent");
  const [submitting, setSubmitting] = useState(false);
  const [finishing, setFinishing] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const c = useQuery({ queryKey: ["change", number], queryFn: () => get<Change>(`/changes/${number}`) });
  const conflicts = useQuery({ queryKey: ["change", number, "conflicts"], queryFn: () => get<Schemas["ConflictOut"][]>(`/changes/${number}/conflicts`) });
  const impact = useQuery({ queryKey: ["change", number, "impact"], queryFn: () => get<Schemas["ImpactOut"]>(`/changes/${number}/impact`) });
  const activity = useQuery({ queryKey: ["change", number, "activity"], queryFn: () => get<Schemas["ActivityOut"][]>(`/changes/${number}/activity`) });
  const act = useMutation({
    mutationFn: (path: string) => post<Change>(`/changes/${number}/${path}`),
    onSuccess: (d) => {
      qc.setQueryData(["change", number], d);
      qc.invalidateQueries({ queryKey: ["change", number] });
      qc.invalidateQueries({ queryKey: ["changes"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't do that.", "error"),
  });

  if (c.error) return <div className="page"><ErrorNote error={c.error} /></div>;
  if (!c.data) return <div className="page" />;
  const d = c.data;
  const s = CHANGE_STATUS[d.status];
  const mine = d.approvals.find((a) => a.approver.id === me.id && a.decision === "pending");
  const editable = agent && ["draft", "awaiting_approval", "approved", "rejected"].includes(d.status);
  const approvedCount = d.approvals.filter((a) => a.decision === "approved").length;

  return (
    <div className="page page--wide">
      <div className="crumbs">
        <Link to="/changes" className="crumbs__back">
          <ArrowLeft size={14} /> Changes
        </Link>
      </div>
      <header className="ticket-head">
        <div style={{ minWidth: 0 }}>
          <div className="ticket-head__meta">
            <span className="mono">{d.ref}</span>
            <Badge tone={s.tone} dot>
              {s.label}
            </Badge>
            <span className="row" style={{ gap: 4 }}>
              {d.change_type === "emergency" ? <Lightning size={13} weight="fill" style={{ color: "var(--red)" }} /> : null}
              {CHANGE_TYPE[d.change_type].label}
            </span>
            <Badge tone={RISK[d.risk].tone} outline>
              {RISK[d.risk].label}
            </Badge>
          </div>
          <h1 className="ticket-head__title">{d.title}</h1>
          <div className="when">
            <CalendarBlank size={16} />
            {windowText(d.planned_start, d.planned_end)}
          </div>
        </div>
        {agent ? (
          <div className="row" style={{ gap: 8, flex: "none" }}>
            {editable ? (
              <Button variant="ghost" onClick={() => nav(`/changes/${d.number}/edit`)}>
                <PencilSimple size={15} /> Edit
              </Button>
            ) : null}
            {editable ? (
              <Button variant="ghost" onClick={() => setCancelling(true)}>
                Cancel change
              </Button>
            ) : null}
            {d.status === "draft" || d.status === "rejected" ? (
              <Button variant="primary" onClick={() => setSubmitting(true)}>
                {d.change_type === "standard" ? "Schedule" : d.status === "rejected" ? "Send again" : "Send for approval"}
              </Button>
            ) : null}
            {d.status === "approved" ? (
              <Button variant="primary" onClick={() => act.mutate("start")} busy={act.isPending}>
                <Play size={14} weight="fill" /> Start
              </Button>
            ) : null}
            {d.status === "in_progress" ? (
              <Button variant="primary" onClick={() => setFinishing(true)}>
                <CheckCircle size={15} weight="bold" /> Finish
              </Button>
            ) : null}
          </div>
        ) : null}
      </header>

      {conflicts.data?.length && ["draft", "awaiting_approval", "approved", "rejected"].includes(d.status) ? (
        <div className="clash">
          <div className="clash__title">
            <Warning size={16} weight="fill" /> {conflicts.data.length === 1 ? "One thing clashes with this window" : `${conflicts.data.length} things clash with this window`}
          </div>
          <ul>
            {conflicts.data.map((x, i) => (
              <li key={i}>
                {x.kind === "freeze" ? <Snowflake size={14} /> : <CalendarBlank size={14} />}
                {x.kind === "change" ? (
                  <Link to={`/changes/${x.number}`}>
                    <span className="mono">{x.ref}</span> {x.title}
                  </Link>
                ) : (
                  <b>{x.title}</b>
                )}
                <span className="muted">
                  {x.detail} · {windowText(x.starts_at, x.ends_at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="detail">
        <div className="detail__main stack" style={{ gap: 14 }}>
          {d.outcome_note ? (
            <section className={`panel section-card section-card--${d.status === "failed" ? "red" : "green"}`}>
              <div className="panel__head">
                <h2>{d.status === "failed" ? "What went wrong" : "Outcome"}</h2>
              </div>
              <div className="panel__body">
                <Markdown source={d.outcome_note} />
              </div>
            </section>
          ) : null}
          <Section title="Why" body={d.reason} />
          <Section title="Plan" body={d.plan} empty="No plan yet." />
          <Section title="How we'll check it worked" body={d.test_plan} />
          <Section title="How we'd undo it" body={d.backout} empty={d.change_type === "standard" ? undefined : "No backout plan yet."} />
          <h2 className="section-title">Activity</h2>
          <ActivityFeed items={activity.data ?? []} entity="change" postTo={`/changes/${number}/notes`} canNote={can("agent", "approver")} queryKey={["change", number, "activity"]} />
        </div>

        <aside className="detail__side">
          {d.change_type !== "standard" && d.approvals.length ? (
            <section className="panel side-card">
              <div className="side-card__label">
                Approvals · {approvedCount} of {d.change_type === "emergency" ? "1 needed" : d.approvals.length}
              </div>
              <ul className="approvers">
                {d.approvals.map((a) => (
                  <li key={a.id}>
                    <Avatar name={a.approver.name} size="sm" />
                    <span style={{ flex: 1, minWidth: 0 }}>
                      <span className="truncate" style={{ display: "block" }}>{a.approver.name}</span>
                      {a.comment ? <span className="approvers__comment">“{a.comment}”</span> : null}
                    </span>
                    <span className={`decision decision--${a.decision}`}>
                      {a.decision === "approved" ? <CheckCircle size={14} weight="fill" /> : a.decision === "rejected" ? <XCircle size={14} weight="fill" /> : null}
                      {a.decision === "pending" ? "Waiting" : a.decision === "approved" ? "Yes" : "No"}
                    </span>
                  </li>
                ))}
              </ul>
              {mine && d.status === "awaiting_approval" ? <DecideBox c={d} /> : null}
            </section>
          ) : null}

          <section className="panel side-card">
            <div className="side-card__label">What it touches</div>
            <ul className="mini-list" style={{ marginTop: 0 }}>
              {d.items.map((i) => (
                <li key={i.id}>
                  <Link to={`/items/${i.id}?tab=impact`}>{i.name}</Link>
                  <span className="faint">{TYPE_LABEL[i.ci_type]}</span>
                </li>
              ))}
              {!d.items.length ? <li className="faint">Nothing picked yet</li> : null}
            </ul>
            {impact.data?.services.length ? (
              <>
                <div className="side-card__label" style={{ marginTop: 14 }}>
                  Services that rely on it
                </div>
                <div className="svc-chips">
                  {impact.data.services.map((sv) => (
                    <Link key={sv.id} to={`/items/${sv.id}`} className="svc-chip">
                      {sv.name}
                    </Link>
                  ))}
                </div>
              </>
            ) : null}
            {impact.data?.incidents.length ? (
              <>
                <div className="side-card__label" style={{ marginTop: 14 }}>
                  Open incidents on these
                </div>
                <ul className="mini-list" style={{ marginTop: 0 }}>
                  {impact.data.incidents.map((t) => (
                    <li key={t.id}>
                      <PriorityTag priority={t.priority} />
                      <Link to={`/desk/${t.number}`}>{t.title}</Link>
                    </li>
                  ))}
                </ul>
              </>
            ) : null}
          </section>

          <section className="panel side-card">
            <dl className="facts">
              <dt>Owner</dt>
              <dd>{d.assignee?.name ?? "Nobody yet"}</dd>
              {d.group ? (
                <>
                  <dt>Group</dt>
                  <dd>{d.group.name}</dd>
                </>
              ) : null}
              <dt>Raised by</dt>
              <dd>{d.created_by?.name ?? "Unknown"}</dd>
              {d.problem ? (
                <>
                  <dt>Fixes</dt>
                  <dd>
                    <Link to={`/problems/${d.problem.number}`}>{d.problem.ref}</Link>
                  </dd>
                </>
              ) : null}
              {d.actual_start ? (
                <>
                  <dt>Started</dt>
                  <dd>{dateTime(d.actual_start)}</dd>
                </>
              ) : null}
              {d.actual_end ? (
                <>
                  <dt>Finished</dt>
                  <dd>{dateTime(d.actual_end)}</dd>
                </>
              ) : null}
            </dl>
          </section>
          <div className="faint record-line">Updated {ago(d.updated_at)}</div>
        </aside>
      </div>
      <SubmitDialog key={`s${d.status}`} c={d} open={submitting} onOpenChange={setSubmitting} />
      <FinishDialog c={d} open={finishing} onOpenChange={setFinishing} />
      <CancelDialog c={d} open={cancelling} onOpenChange={setCancelling} />
    </div>
  );
}
