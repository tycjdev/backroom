import { ArrowDown, ArrowUp, Copy, Lightning, PaperPlaneTilt, Plus, Trash, WebhooksLogo } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del, get, post, put, type Page, type Schemas } from "../../api/client";
import { ago } from "../../lib/format";
import { PRIORITY } from "../../lib/desk";
import { HARDWARE, SERVICES, TYPE_LABEL } from "../../lib/labels";
import { Badge, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, Select, Textarea, useToast } from "../../ui";
import { PersonPicker, type PersonOption } from "../../ui/pickers";

type Val = string | number | null;
interface Cond {
  field: string;
  op: string;
  value: Val;
}
interface Act {
  type: string;
  value: Val;
}
interface Rule {
  id: number;
  name: string;
  active: boolean;
  match: "all" | "any";
  conditions: Cond[];
  actions: Act[];
  sort: number;
  stop: boolean;
  runs: number;
  last_run_at: string | null;
}
interface Hook {
  id: number;
  name: string;
  url: string;
  format: "json" | "chat";
  events: string[];
  active: boolean;
  secret_hint: string;
  last_status: number | null;
  last_error: string | null;
  last_sent_at: string | null;
  deliveries: number;
  failures: number;
  secret?: string;
}

const FIELDS: Record<string, string> = {
  text: "Title or description",
  title: "Title",
  channel: "Came in by",
  ticket_type: "Type",
  priority: "Priority",
  category_id: "Category",
  requester_id: "Requester",
  requester_department_id: "Requester's department",
  ci_type: "Affected item type",
  catalogue_item_id: "Catalogue item",
};
const TEXT_FIELDS = ["text", "title"];
const CHANNELS: Record<string, string> = { portal: "the portal", email: "email", agent: "IT logging it", api: "the API" };
const TYPES: Record<string, string> = { incident: "Incident", request: "Request" };
const ACTIONS: Record<string, string> = {
  set_group: "Put it in group",
  set_assignee: "Give it to",
  set_category: "Set category",
  set_priority: "Raise priority to",
  notify: "Notify",
  add_note: "Add an internal note",
};
const EVENTS: Record<string, string> = {
  "ticket.created": "Ticket raised",
  "ticket.assigned": "Ticket assigned",
  "ticket.resolved": "Ticket resolved",
  "ticket.sla_breached": "Ticket past its target",
  "problem.created": "Problem opened",
  "problem.resolved": "Problem resolved",
  "change.submitted": "Change sent for approval",
  "change.approved": "Change approved",
  "change.rejected": "Change rejected",
  "change.completed": "Change completed",
  "change.failed": "Change failed",
};

interface Lookups {
  groups: Map<number, string>;
  agents: Map<number, string>;
  categories: Map<number, string>;
  departments: Map<number, string>;
  catalogue: Map<number, string>;
  people: Map<number, string>;
}

function useLookups(): Lookups {
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups") });
  const agents = useQuery({ queryKey: ["users", "agents"], queryFn: () => get<Page<Schemas["UserOut"]>>("/users", { role: "agent", limit: 200 }) });
  const admins = useQuery({ queryKey: ["users", "admins"], queryFn: () => get<Page<Schemas["UserOut"]>>("/users", { role: "admin", limit: 200 }) });
  const cats = useQuery({ queryKey: ["categories"], queryFn: () => get<Schemas["CategoryOut"][]>("/categories") });
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => get<Schemas["DepartmentOut"][]>("/departments") });
  const cat = useQuery({ queryKey: ["catalogue", "all"], queryFn: () => get<Schemas["CatalogueOut"][]>("/catalogue", { include_inactive: true }) });
  const staff = [...(agents.data?.items ?? []), ...(admins.data?.items ?? [])].filter((u) => u.is_active);
  return {
    groups: new Map((groups.data ?? []).map((g) => [g.id, g.name])),
    agents: new Map(staff.map((u) => [u.id, u.name])),
    categories: new Map((cats.data ?? []).map((c) => [c.id, c.name])),
    departments: new Map((depts.data ?? []).map((d) => [d.id, d.name])),
    catalogue: new Map((cat.data ?? []).map((c) => [c.id, c.name])),
    people: new Map(staff.map((u) => [u.id, u.name])),
  };
}

function valueText(field: string, v: Val, l: Lookups): string {
  if (v === null || v === "") return "…";
  switch (field) {
    case "channel":
      return CHANNELS[String(v)] ?? String(v);
    case "ticket_type":
      return TYPES[String(v)] ?? String(v);
    case "priority":
      return PRIORITY[String(v)]?.label ?? String(v);
    case "category_id":
      return l.categories.get(Number(v)) ?? "a removed category";
    case "requester_department_id":
      return l.departments.get(Number(v)) ?? "a removed department";
    case "catalogue_item_id":
      return l.catalogue.get(Number(v)) ?? "a removed item";
    case "ci_type":
      return (TYPE_LABEL[String(v)] ?? String(v)).toLowerCase();
    case "requester_id":
      return l.people.get(Number(v)) ?? `person #${v}`;
    default:
      return String(v);
  }
}

function condText(c: Cond, l: Lookups): string {
  const name = FIELDS[c.field] ?? c.field;
  if (TEXT_FIELDS.includes(c.field)) {
    const words = String(c.value ?? "")
      .split(",")
      .map((w) => w.trim())
      .filter(Boolean)
      .map((w) => `“${w}”`);
    const list = words.length > 1 ? `${words.slice(0, -1).join(", ")} or ${words[words.length - 1]}` : words[0] ?? "…";
    return `${name.toLowerCase()} ${c.op === "contains" ? "mentions" : "doesn't mention"} ${list}`;
  }
  if (c.field === "channel") return `it came in by ${valueText(c.field, c.value, l)}${c.op === "is_not" ? " (not)" : ""}`;
  return `${name.toLowerCase()} ${c.op === "is_not" ? "isn't" : "is"} ${valueText(c.field, c.value, l)}`;
}

function actText(a: Act, l: Lookups): string {
  switch (a.type) {
    case "set_group":
      return `put it in ${l.groups.get(Number(a.value)) ?? "a removed group"}`;
    case "set_assignee":
      return `give it to ${l.agents.get(Number(a.value)) ?? "someone who left"}`;
    case "set_category":
      return `file it under ${l.categories.get(Number(a.value)) ?? "a removed category"}`;
    case "set_priority":
      return `raise it to ${PRIORITY[String(a.value)]?.label ?? a.value}`;
    case "notify":
      return `tell ${l.people.get(Number(a.value)) ?? `person #${a.value}`}`;
    case "add_note":
      return "add a note for the agent";
    default:
      return a.type;
  }
}

function ValueInput({ field, value, onChange, l, id }: { field: string; value: Val; onChange: (v: Val) => void; l: Lookups; id?: string }) {
  const [person, setPerson] = useState<PersonOption | null>(
    field === "requester_id" && value ? { id: Number(value), label: l.people.get(Number(value)) ?? `Person #${value}` } : null,
  );
  const opts = (m: Map<number, string> | Record<string, string>) =>
    (m instanceof Map ? [...m.entries()] : Object.entries(m)).map(([k, v]) => (
      <option key={k} value={k}>
        {v}
      </option>
    ));
  const num = (e: React.ChangeEvent<HTMLSelectElement>) => onChange(e.target.value ? Number(e.target.value) : null);
  const str = (e: React.ChangeEvent<HTMLSelectElement>) => onChange(e.target.value || null);
  switch (field) {
    case "text":
    case "title":
      return <Input id={id} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} placeholder="wifi, wi-fi, vpn" />;
    case "channel":
      return (
        <Select id={id} value={String(value ?? "")} onChange={str}>
          <option value="">Choose…</option>
          {opts({ portal: "Portal", email: "Email", agent: "Logged by IT", api: "API" })}
        </Select>
      );
    case "ticket_type":
      return (
        <Select id={id} value={String(value ?? "")} onChange={str}>
          <option value="">Choose…</option>
          {opts(TYPES)}
        </Select>
      );
    case "priority":
      return (
        <Select id={id} value={String(value ?? "")} onChange={str}>
          <option value="">Choose…</option>
          {Object.entries(PRIORITY).map(([k, p]) => (
            <option key={k} value={k}>
              {p.label} · {p.long}
            </option>
          ))}
        </Select>
      );
    case "ci_type":
      return (
        <Select id={id} value={String(value ?? "")} onChange={str}>
          <option value="">Choose…</option>
          {[...HARDWARE, ...SERVICES].map((t) => (
            <option key={t} value={t}>
              {TYPE_LABEL[t]}
            </option>
          ))}
        </Select>
      );
    case "requester_id":
      return (
        <PersonPicker
          id={id}
          value={person}
          onChange={(o) => {
            setPerson(o);
            onChange(o ? o.id : null);
          }}
        />
      );
    default: {
      const m =
        field === "category_id" ? l.categories : field === "requester_department_id" ? l.departments : field === "catalogue_item_id" ? l.catalogue : new Map<number, string>();
      return (
        <Select id={id} value={String(value ?? "")} onChange={num}>
          <option value="">Choose…</option>
          {opts(m)}
        </Select>
      );
    }
  }
}

function ActionValue({ a, onChange, l }: { a: Act; onChange: (v: Val) => void; l: Lookups }) {
  const [person, setPerson] = useState<PersonOption | null>(
    a.type === "notify" && a.value ? { id: Number(a.value), label: l.people.get(Number(a.value)) ?? `Person #${a.value}` } : null,
  );
  const pick = (m: Map<number, string>) => (
    <Select value={String(a.value ?? "")} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)} aria-label={ACTIONS[a.type]}>
      <option value="">Choose…</option>
      {[...m.entries()].map(([k, v]) => (
        <option key={k} value={k}>
          {v}
        </option>
      ))}
    </Select>
  );
  if (a.type === "set_group") return pick(l.groups);
  if (a.type === "set_assignee") return pick(l.agents);
  if (a.type === "set_category") return pick(l.categories);
  if (a.type === "set_priority")
    return (
      <Select value={String(a.value ?? "")} onChange={(e) => onChange(e.target.value || null)} aria-label="Priority">
        <option value="">Choose…</option>
        {Object.entries(PRIORITY).map(([k, p]) => (
          <option key={k} value={k}>
            {p.label} · {p.long}
          </option>
        ))}
      </Select>
    );
  if (a.type === "notify")
    return (
      <PersonPicker
        value={person}
        onChange={(o) => {
          setPerson(o);
          onChange(o ? o.id : null);
        }}
      />
    );
  return <Textarea rows={2} value={String(a.value ?? "")} onChange={(e) => onChange(e.target.value)} placeholder="Check the floor's access point before anything else." aria-label="Note" />;
}

function RuleEditor({ rule, open, onOpenChange, l }: { rule: Rule | null; open: boolean; onOpenChange: (v: boolean) => void; l: Lookups }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(rule?.name ?? "");
  const [match, setMatch] = useState<"all" | "any">(rule?.match ?? "all");
  const [conds, setConds] = useState<Cond[]>(rule?.conditions ?? [{ field: "text", op: "contains", value: "" }]);
  const [acts, setActs] = useState<Act[]>(rule?.actions ?? [{ type: "set_group", value: null }]);
  const [stop, setStop] = useState(rule?.stop ?? false);
  const [active, setActive] = useState(rule?.active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const setCond = (i: number, c: Partial<Cond>) => setConds(conds.map((x, j) => (j === i ? { ...x, ...c } : x)));
  const setAct = (i: number, a: Partial<Act>) => setActs(acts.map((x, j) => (j === i ? { ...x, ...a } : x)));

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim(), match, conditions: conds, actions: acts, stop, active };
      if (rule) await put(`/rules/${rule.id}`, body);
      else await post("/rules", body);
      qc.invalidateQueries({ queryKey: ["rules"] });
      toast(rule ? "Rule saved" : "Rule added. It runs on the next ticket.");
      onOpenChange(false);
    } catch (e) {
      const err = e as { detail?: string; errors?: { message: string }[]; title?: string };
      setError(err.errors?.[0]?.message ?? err.detail ?? err.title ?? "Couldn't save the rule.");
    } finally {
      setBusy(false);
    }
  };
  const complete = name.trim() && acts.length && acts.every((a) => a.value !== null && a.value !== "") && conds.every((c) => c.value !== null && c.value !== "");

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title={rule ? `Edit “${rule.name}”` : "New routing rule"}
      description="Runs once on every new ticket, before its clock starts. A rule fills in what's blank and never moves a ticket an agent already routed."
      footer={
        <>
          {error ? (
            <span className="field__error" style={{ marginRight: "auto" }}>
              {error}
            </span>
          ) : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={save} busy={busy} disabled={!complete}>
            Save rule
          </Button>
        </>
      }
    >
      <Field label="Name">{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} placeholder="Wi-Fi and VPN go to Network" />}</Field>

      <div className="rule-block">
        <div className="rule-block__head">
          <span className="rule-word">When</span>
          {conds.length > 1 ? (
            <Select value={match} onChange={(e) => setMatch(e.target.value as "all" | "any")} aria-label="Match" style={{ width: "auto" }}>
              <option value="all">all of these are true</option>
              <option value="any">any of these is true</option>
            </Select>
          ) : (
            <span className="muted">{conds.length ? "this is true" : "any ticket comes in"}</span>
          )}
        </div>
        {conds.map((c, i) => (
          <div key={i} className="rule-row">
            <Select
              value={c.field}
              aria-label="Field"
              onChange={(e) => {
                const field = e.target.value;
                setCond(i, { field, op: TEXT_FIELDS.includes(field) ? "contains" : "is", value: null });
              }}
            >
              {Object.entries(FIELDS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
            <Select value={c.op} onChange={(e) => setCond(i, { op: e.target.value })} aria-label="Test">
              {TEXT_FIELDS.includes(c.field) ? (
                <>
                  <option value="contains">mentions any of</option>
                  <option value="not_contains">mentions none of</option>
                </>
              ) : (
                <>
                  <option value="is">is</option>
                  <option value="is_not">isn't</option>
                </>
              )}
            </Select>
            <ValueInput key={`${i}-${c.field}`} field={c.field} value={c.value} onChange={(value) => setCond(i, { value })} l={l} />
            <Button variant="ghost" icon size="sm" aria-label="Remove condition" onClick={() => setConds(conds.filter((_, j) => j !== i))}>
              <Trash size={14} />
            </Button>
          </div>
        ))}
        <Button size="sm" variant="ghost" onClick={() => setConds([...conds, { field: "text", op: "contains", value: "" }])}>
          <Plus size={14} /> Add a condition
        </Button>
      </div>

      <div className="rule-block">
        <div className="rule-block__head">
          <span className="rule-word">Then</span>
        </div>
        {acts.map((a, i) => (
          <div key={i} className="rule-row rule-row--act">
            <Select value={a.type} onChange={(e) => setAct(i, { type: e.target.value, value: null })} aria-label="Action">
              {Object.entries(ACTIONS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
            <ActionValue key={`${i}-${a.type}`} a={a} onChange={(value) => setAct(i, { value })} l={l} />
            <Button variant="ghost" icon size="sm" aria-label="Remove action" disabled={acts.length === 1} onClick={() => setActs(acts.filter((_, j) => j !== i))}>
              <Trash size={14} />
            </Button>
          </div>
        ))}
        <Button size="sm" variant="ghost" onClick={() => setActs([...acts, { type: "set_priority", value: null }])}>
          <Plus size={14} /> Add an action
        </Button>
      </div>

      <div className="row" style={{ gap: 24, marginTop: 8 }}>
        <label className="check">
          <input type="checkbox" checked={stop} onChange={(e) => setStop(e.target.checked)} /> Stop here when this rule matches
        </label>
        <label className="check">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> On
        </label>
      </div>
    </Dialog>
  );
}

function Rules({ l }: { l: Lookups }) {
  const qc = useQueryClient();
  const toast = useToast();
  const rules = useQuery({ queryKey: ["rules"], queryFn: () => get<Rule[]>("/rules") });
  const [editing, setEditing] = useState<Rule | null | "new">(null);
  const list = rules.data ?? [];
  const reorder = async (i: number, d: number) => {
    const ids = list.map((r) => r.id);
    const [x] = ids.splice(i, 1);
    ids.splice(i + d, 0, x);
    await put("/rules-order", { ids });
    qc.invalidateQueries({ queryKey: ["rules"] });
  };
  const toggle = async (r: Rule) => {
    await put(`/rules/${r.id}`, { name: r.name, match: r.match, conditions: r.conditions, actions: r.actions, stop: r.stop, active: !r.active });
    qc.invalidateQueries({ queryKey: ["rules"] });
    toast(r.active ? `“${r.name}” is off` : `“${r.name}” is on`);
  };
  const remove = async (r: Rule) => {
    await del(`/rules/${r.id}`);
    qc.invalidateQueries({ queryKey: ["rules"] });
    toast(`Removed “${r.name}”`);
  };
  return (
    <section className="panel">
      <div className="panel__head">
        <div style={{ flex: 1 }}>
          <h2>Routing rules</h2>
          <div className="panel__sub">Checked top to bottom on every new ticket, from the portal, email, IT or the API.</div>
        </div>
        <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
          <Plus size={14} /> New rule
        </Button>
      </div>
      {rules.error ? <ErrorNote error={rules.error} /> : null}
      {rules.data && !list.length ? (
        <Empty icon={<Lightning size={22} />} title="No rules yet" action={<Button onClick={() => setEditing("new")}>Write the first one</Button>}>
          Send Wi-Fi tickets straight to Network, or raise anything from the finance team before month end.
        </Empty>
      ) : null}
      <ol className="rules">
        {list.map((r, i) => (
          <li key={r.id} className={`rule ${r.active ? "" : "is-off"}`}>
            <div className="rule__order">
              <Button variant="ghost" icon size="sm" aria-label="Move up" disabled={i === 0} onClick={() => reorder(i, -1)}>
                <ArrowUp size={13} />
              </Button>
              <span className="rule__n num">{i + 1}</span>
              <Button variant="ghost" icon size="sm" aria-label="Move down" disabled={i === list.length - 1} onClick={() => reorder(i, 1)}>
                <ArrowDown size={13} />
              </Button>
            </div>
            <button type="button" className="rule__main" onClick={() => setEditing(r)}>
              <div className="rule__name">
                {r.name}
                {!r.active ? <Badge>Off</Badge> : null}
                {r.stop ? <Badge tone="neutral" outline>Stops here</Badge> : null}
              </div>
              <div className="rule__text">
                <span className="rule-word">When</span>{" "}
                {r.conditions.length ? r.conditions.map((c) => condText(c, l)).join(r.match === "any" ? ", or " : ", and ") : "any ticket comes in"}
                <span className="rule-word rule-word--then">then</span> {r.actions.map((a) => actText(a, l)).join(", ")}
              </div>
            </button>
            <div className="rule__meta">
              <div className="num">{r.runs === 1 ? "1 match" : `${r.runs} matches`}</div>
              <div className="muted">{r.last_run_at ? `last ${ago(r.last_run_at)}` : "not yet"}</div>
            </div>
            <div className="rule__actions">
              <Button size="sm" variant="ghost" onClick={() => toggle(r)}>
                {r.active ? "Turn off" : "Turn on"}
              </Button>
              <Button variant="ghost" icon size="sm" aria-label={`Remove ${r.name}`} onClick={() => remove(r)}>
                <Trash size={14} />
              </Button>
            </div>
          </li>
        ))}
      </ol>
      {editing ? (
        <RuleEditor key={editing === "new" ? "new" : editing.id} rule={editing === "new" ? null : editing} open onOpenChange={(v) => !v && setEditing(null)} l={l} />
      ) : null}
    </section>
  );
}

function HookEditor({ hook, open, onOpenChange, onCreated }: { hook: Hook | null; open: boolean; onOpenChange: (v: boolean) => void; onCreated: (h: Hook) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(hook?.name ?? "");
  const [url, setUrl] = useState(hook?.url ?? "");
  const [format, setFormat] = useState<"json" | "chat">(hook?.format ?? "json");
  const [events, setEvents] = useState<string[]>(hook?.events ?? ["ticket.created", "ticket.sla_breached"]);
  const [active, setActive] = useState(hook?.active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim(), url: url.trim(), format, events, active };
      if (hook) {
        await put(`/webhooks/${hook.id}`, body);
        toast("Webhook saved");
      } else {
        onCreated(await post<Hook>("/webhooks", body));
      }
      qc.invalidateQueries({ queryKey: ["webhooks"] });
      onOpenChange(false);
    } catch (e) {
      const err = e as { detail?: string; errors?: { message: string }[]; title?: string };
      setError(err.errors?.[0]?.message ?? err.detail ?? err.title ?? "Couldn't save the webhook.");
    } finally {
      setBusy(false);
    }
  };
  const groups = [
    ["Tickets", Object.keys(EVENTS).filter((e) => e.startsWith("ticket."))],
    ["Problems", Object.keys(EVENTS).filter((e) => e.startsWith("problem."))],
    ["Changes", Object.keys(EVENTS).filter((e) => e.startsWith("change."))],
  ] as const;
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title={hook ? `Edit “${hook.name}”` : "New webhook"}
      description="Backroom posts to this address when the things you tick happen. Deliveries retry with backoff if the receiver is down."
      footer={
        <>
          {error ? (
            <span className="field__error" style={{ marginRight: "auto" }}>
              {error}
            </span>
          ) : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={save} busy={busy} disabled={!name.trim() || !url.trim() || !events.length}>
            Save webhook
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label="Name">{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} placeholder="IT channel in Slack" />}</Field>
        <Field label="Send as">
          {(id) => (
            <Select id={id} value={format} onChange={(e) => setFormat(e.target.value as "json" | "chat")}>
              <option value="json">Signed JSON, for your own systems</option>
              <option value="chat">A chat message (Slack, Teams, Google Chat)</option>
            </Select>
          )}
        </Field>
      </div>
      <Field label="Address" hint={format === "chat" ? "Paste the incoming webhook address from your chat app." : "Backroom signs every request so the receiver can check it came from here."}>
        {(id) => <Input id={id} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://hooks.example.com/backroom" inputMode="url" />}
      </Field>
      <div className="event-groups">
        {groups.map(([label, keys]) => (
          <fieldset key={label} className="event-group">
            <legend>{label}</legend>
            {keys.map((k) => (
              <label key={k} className="check">
                <input type="checkbox" checked={events.includes(k)} onChange={(e) => setEvents(e.target.checked ? [...events, k] : events.filter((x) => x !== k))} />
                {EVENTS[k]}
              </label>
            ))}
          </fieldset>
        ))}
      </div>
      <label className="check" style={{ marginTop: 8 }}>
        <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> On
      </label>
    </Dialog>
  );
}

function SecretDialog({ hook, onClose }: { hook: Hook; onClose: () => void }) {
  const toast = useToast();
  const copy = async () => {
    await navigator.clipboard.writeText(hook.secret ?? "");
    toast("Copied");
  };
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && onClose()}
      title="Save the signing secret"
      description="This is the only time it's shown. Your receiver uses it to check each request really came from Backroom."
      footer={
        <Button variant="primary" onClick={onClose}>
          I've saved it
        </Button>
      }
    >
      <div className="secret">
        <code>{hook.secret}</code>
        <Button size="sm" variant="secondary" onClick={copy}>
          <Copy size={14} /> Copy
        </Button>
      </div>
      <p className="muted" style={{ fontSize: "var(--text-sm)" }}>
        Each request carries a <code>Backroom-Signature</code> header like <code>t=1735000000,v1=…</code>. Work out HMAC-SHA256 of <code>t</code>, a full stop and the raw body, keyed with this secret, and compare it with <code>v1</code>.
      </p>
    </Dialog>
  );
}

function Webhooks() {
  const qc = useQueryClient();
  const toast = useToast();
  const hooks = useQuery({ queryKey: ["webhooks"], queryFn: () => get<Hook[]>("/webhooks") });
  const [editing, setEditing] = useState<Hook | null | "new">(null);
  const [secret, setSecret] = useState<Hook | null>(null);
  const [testing, setTesting] = useState<number | null>(null);
  const test = async (h: Hook) => {
    setTesting(h.id);
    try {
      const r = await post<{ ok: boolean; status: number | null; error: string | null }>(`/webhooks/${h.id}/test`);
      if (r.ok) toast(`${h.name} answered ${r.status}`);
      else toast(`${h.name} didn't take it: ${r.error}`, "error");
      qc.invalidateQueries({ queryKey: ["webhooks"] });
    } finally {
      setTesting(null);
    }
  };
  const rotate = async (h: Hook) => {
    setSecret(await post<Hook>(`/webhooks/${h.id}/secret`));
    qc.invalidateQueries({ queryKey: ["webhooks"] });
  };
  const remove = async (h: Hook) => {
    await del(`/webhooks/${h.id}`);
    qc.invalidateQueries({ queryKey: ["webhooks"] });
    toast(`Removed ${h.name}`);
  };
  const list = hooks.data ?? [];
  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <div className="panel__head">
        <div style={{ flex: 1 }}>
          <h2>Webhooks</h2>
          <div className="panel__sub">Tell chat channels and other systems when tickets, problems and changes move.</div>
        </div>
        <Button size="sm" variant="secondary" onClick={() => setEditing("new")}>
          <Plus size={14} /> New webhook
        </Button>
      </div>
      {hooks.error ? <ErrorNote error={hooks.error} /> : null}
      {hooks.data && !list.length ? (
        <Empty icon={<WebhooksLogo size={22} />} title="No webhooks yet">
          Post new P1s to your IT channel, or feed resolved tickets into a dashboard.
        </Empty>
      ) : null}
      {list.length ? (
        <div className="table-wrap"><table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Sends</th>
              <th>Last delivery</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {list.map((h) => (
              <tr key={h.id} className={h.active ? "" : "is-muted"}>
                <td>
                  <button type="button" className="link-button strong" onClick={() => setEditing(h)}>
                    {h.name}
                  </button>
                  <div className="muted hook-url">{h.url}</div>
                </td>
                <td>
                  <div>{h.events.length === 1 ? EVENTS[h.events[0]] : `${h.events.length} events`}</div>
                  <div className="muted">{h.format === "chat" ? "Chat message" : "Signed JSON"}</div>
                </td>
                <td>
                  {h.last_sent_at ? (
                    <>
                      {h.last_error ? (
                        <Badge tone="red" dot>
                          Failed{h.last_status ? ` · ${h.last_status}` : ""}
                        </Badge>
                      ) : (
                        <Badge tone="green" dot>
                          Delivered · {h.last_status}
                        </Badge>
                      )}
                      <div className="muted" title={h.last_error ?? undefined}>
                        {ago(h.last_sent_at)}
                        {h.failures ? ` · ${h.failures} of ${h.deliveries} failed` : ""}
                      </div>
                    </>
                  ) : (
                    <span className="muted">Nothing sent yet</span>
                  )}
                </td>
                <td className="t-right nowrap">
                  <Button size="sm" variant="ghost" busy={testing === h.id} onClick={() => test(h)}>
                    <PaperPlaneTilt size={14} /> Send a test
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => rotate(h)}>
                    New secret
                  </Button>
                  <Button variant="ghost" icon size="sm" aria-label={`Remove ${h.name}`} onClick={() => remove(h)}>
                    <Trash size={14} />
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      ) : null}
      {editing ? (
        <HookEditor
          key={editing === "new" ? "new" : editing.id}
          hook={editing === "new" ? null : editing}
          open
          onOpenChange={(v) => !v && setEditing(null)}
          onCreated={setSecret}
        />
      ) : null}
      {secret ? <SecretDialog hook={secret} onClose={() => setSecret(null)} /> : null}
    </section>
  );
}

export default function Automation() {
  const l = useLookups();
  return (
    <div className="page page--narrow">
      <PageHead title="Automation" sub="Route new tickets without anyone triaging them, and tell other tools what's happening." />
      <Rules l={l} />
      <Webhooks />
    </div>
  );
}
