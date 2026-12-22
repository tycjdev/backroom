import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, post, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { useSession } from "../../app/session";
import { IMPACT_HINT, LEVEL, PRIORITY, URGENCY_HINT } from "../../lib/desk";
import { Button, Dialog, Field, Input, Select, Textarea, useToast } from "../../ui";
import { ItemPicker, PersonPicker, type PersonOption } from "../../ui/pickers";
import type { Ticket } from "./parts";

export function priorityFor(impact: number, urgency: number) {
  const s = impact + urgency;
  return s <= 2 ? "p1" : s === 3 ? "p2" : s === 4 ? "p3" : "p4";
}

export function ImpactUrgency({
  impact,
  urgency,
  onImpact,
  onUrgency,
}: {
  impact: number;
  urgency: number;
  onImpact: (v: number) => void;
  onUrgency: (v: number) => void;
}) {
  const p = priorityFor(impact, urgency);
  return (
    <div className="iu">
      <Field label="Impact" hint={IMPACT_HINT[impact]}>
{(id) => (
<Select id={id} value={impact} onChange={(e) => onImpact(Number(e.target.value))}>
          {[1, 2, 3].map((n) => (
            <option key={n} value={n}>
              {LEVEL[n]}
            </option>
          ))}
        </Select>
)}
</Field>
      <Field label="Urgency" hint={URGENCY_HINT[urgency]}>
{(id) => (
<Select id={id} value={urgency} onChange={(e) => onUrgency(Number(e.target.value))}>
          {[1, 2, 3].map((n) => (
            <option key={n} value={n}>
              {LEVEL[n]}
            </option>
          ))}
        </Select>
)}
</Field>
      <div className="iu__result">
        <span className="field__label">Priority</span>
        <span className={`pri pri--${p} pri--lg`}>
          {PRIORITY[p].label} · {PRIORITY[p].long}
        </span>
      </div>
    </div>
  );
}

export function NewTicket({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onCreated: (number: number) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const { me } = useSession();
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups"), enabled: open });
  const f = useForm({
    ticket_type: "incident",
    requester: null as PersonOption | null,
    title: "",
    description: "",
    impact: 3,
    urgency: 3,
    group_id: "",
    mine: true,
    ci: null as PersonOption | null,
  });
  const [busy, setBusy] = useState(false);
  const v = f.values;
  const myGroups = groups.data?.filter((g) => g.members.some((m) => m.id === me.id)) ?? [];

  const submit = async () => {
    setBusy(true);
    try {
      const t = await post<Ticket>("/tickets", {
        ticket_type: v.ticket_type,
        requester_id: v.requester?.id ?? me.id,
        title: v.title,
        description: v.description,
        impact: v.impact,
        urgency: v.urgency,
        group_id: v.group_id ? Number(v.group_id) : (myGroups[0]?.id ?? null),
        assignee_id: v.mine ? me.id : null,
        ci_id: v.ci?.id ?? null,
      });
      qc.invalidateQueries({ queryKey: ["tickets"] });
      toast(`${t.ref} logged`);
      onOpenChange(false);
      f.reset();
      onCreated(t.number);
    } catch (e) {
      f.fail(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title="Log a ticket"
      description="For a call, a walk-up or anything you spotted yourself. The requester gets an email with the number."
      footer={
        <>
          {f.formError ? <span className="field__error" style={{ marginRight: "auto" }}>{f.formError}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={submit} busy={busy} disabled={!v.title.trim()}>
            Log ticket
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <div className="span-2">
          <div className="segmented" role="radiogroup" aria-label="Type">
            {[
              ["incident", "Something is broken"],
              ["request", "Someone needs something"],
            ].map(([k, label]) => (
              <button key={k} role="radio" aria-checked={v.ticket_type === k} className={v.ticket_type === k ? "is-on" : ""} onClick={() => f.set("ticket_type", k)}>
                {label}
              </button>
            ))}
          </div>
        </div>
        <Field label="Requester" hint="Leave empty if it's yours." error={f.errors.requester_id}>
{(id) => (
<PersonPicker id={id} value={v.requester} onChange={(o) => f.set("requester", o)} placeholder="Who is it for?" />
)}
</Field>
        <Field label="Device or service" hint="Optional">
{(id) => (
<ItemPicker id={id} value={v.ci} onChange={(o) => f.set("ci", o)} placeholder="Which one is affected?" />
)}
</Field>
        <div className="span-2">
          <Field label="Title" error={f.errors.title}>
{(id) => (
<Input id={id} value={v.title} onChange={(e) => f.set("title", e.target.value)} placeholder="Outlook keeps asking for a password" autoFocus />
)}
</Field>
        </div>
        <div className="span-2">
          <Field label="Details" hint="Markdown works." error={f.errors.description}>
{(id) => (
<Textarea id={id} rows={4} value={v.description} onChange={(e) => f.set("description", e.target.value)} />
)}
</Field>
        </div>
        <div className="span-2">
          <ImpactUrgency impact={v.impact} urgency={v.urgency} onImpact={(n) => f.set("impact", n)} onUrgency={(n) => f.set("urgency", n)} />
        </div>
        <Field label="Group" error={f.errors.group_id}>
{(id) => (
<Select id={id} value={v.group_id} onChange={(e) => f.set("group_id", e.target.value)}>
            <option value="">{myGroups[0] ? `${myGroups[0].name} (yours)` : "No group"}</option>
            {groups.data?.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </Select>
)}
</Field>
        <Field label="Owner">
{(id) => (
<label className="check" style={{ height: 34 }}>
            <input id={id} type="checkbox" checked={v.mine} onChange={(e) => f.set("mine", e.target.checked)} />
            Assign it to me
          </label>
)}
</Field>
      </div>
    </Dialog>
  );
}
