import { MagnifyingGlass, Plus, Bug } from "@phosphor-icons/react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { get, post, type Page, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { useSession } from "../../app/session";
import { ago } from "../../lib/format";
import { PROBLEM_STATUS } from "../../lib/itil";
import { Avatar, Badge, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, Select, SkeletonRows, Textarea } from "../../ui";
import { ItemPicker, useDebounced, type PersonOption } from "../../ui/pickers";
import { PriorityTag } from "../desk/parts";

type Row = Schemas["ProblemRow"];

function NewProblem({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { me } = useSession();
  const f = useForm({ title: "", description: "", priority: "p3", ci: null as PersonOption | null, tickets: "" });
  const [busy, setBusy] = useState(false);
  const v = f.values;
  const submit = async () => {
    setBusy(true);
    try {
      const nums = v.tickets.split(/[\s,]+/).map((s) => Number(s.toUpperCase().replace(/^(INC|REQ)-/, ""))).filter(Boolean);
      const p = await post<Schemas["ProblemOut"]>("/problems", {
        title: v.title,
        description: v.description,
        priority: v.priority,
        ci_id: v.ci?.id ?? null,
        assignee_id: me.id,
        ticket_numbers: nums,
      });
      qc.invalidateQueries({ queryKey: ["problems"] });
      onOpenChange(false);
      nav(`/problems/${p.number}`);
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
      title="Open a problem"
      description="When the same thing keeps breaking, track the cause here. Link the incidents so you can close them together."
      footer={
        <>
          {f.formError ? <span className="field__error" style={{ marginRight: "auto" }}>{f.formError}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={submit} busy={busy} disabled={v.title.trim().length < 3}>
            Open problem
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <div className="span-2">
          <Field label="What keeps happening" error={f.errors.title}>
            {(id) => <Input id={id} value={v.title} onChange={(e) => f.set("title", e.target.value)} placeholder="ERP reports time out at month-end" autoFocus />}
          </Field>
        </div>
        <div className="span-2">
          <Field label="What you know so far">{(id) => <Textarea id={id} rows={4} value={v.description} onChange={(e) => f.set("description", e.target.value)} />}</Field>
        </div>
        <Field label="Item involved" hint="Optional">
          {(id) => <ItemPicker id={id} value={v.ci} onChange={(o) => f.set("ci", o)} />}
        </Field>
        <Field label="Priority">
          {(id) => (
            <Select id={id} value={v.priority} onChange={(e) => f.set("priority", e.target.value)}>
              <option value="p1">P1 · Critical</option>
              <option value="p2">P2 · High</option>
              <option value="p3">P3 · Medium</option>
              <option value="p4">P4 · Low</option>
            </Select>
          )}
        </Field>
        <div className="span-2">
          <Field label="Incidents to link" hint="Numbers, separated by commas: INC-1004, INC-1011" error={f.errors.ticket_numbers}>
            {(id) => <Input id={id} value={v.tickets} onChange={(e) => f.set("tickets", e.target.value)} />}
          </Field>
        </div>
      </div>
    </Dialog>
  );
}

export default function Problems() {
  const nav = useNavigate();
  const { can } = useSession();
  const [state, setState] = useState("open");
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 250);
  const [adding, setAdding] = useState(false);
  const list = useQuery({
    queryKey: ["problems", state, dq],
    queryFn: () => get<Page<Row>>("/problems", { state, q: dq, limit: 100 }),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="page">
      <PageHead
        title="Problems"
        sub="The causes behind repeat incidents, and the workarounds until they're fixed."
        actions={
          can("agent") ? (
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus size={15} weight="bold" /> Open a problem
            </Button>
          ) : null
        }
      />
      <section className="panel">
        <div className="toolbar">
          <div className="segmented">
            {[
              ["open", "Open"],
              ["known_error", "Known errors"],
              ["closed", "Resolved"],
            ].map(([k, label]) => (
              <button key={k} className={state === k ? "is-on" : ""} onClick={() => setState(k)}>
                {label}
              </button>
            ))}
          </div>
          <div className="search" style={{ marginLeft: 8 }}>
            <MagnifyingGlass size={15} />
            <Input placeholder="Search problems" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search problems" />
          </div>
        </div>
        {list.error ? <ErrorNote error={list.error} /> : null}
        {list.data && !list.data.items.length ? (
          <Empty icon={<Bug size={22} />} title={state === "known_error" ? "No known errors" : "No problems here"}>
            Start one from an incident that keeps coming back. Use Start a problem on the ticket.
          </Empty>
        ) : (
          <div className="table-wrap"><table className="table table--tickets">
            <thead>
              <tr>
                <th style={{ width: 52 }}>Pri</th>
                <th>Problem</th>
                <th>Status</th>
                <th>Incidents</th>
                <th>Owner</th>
                <th style={{ textAlign: "right" }}>Updated</th>
              </tr>
            </thead>
            {list.isLoading ? (
              <SkeletonRows cols={6} />
            ) : (
              <tbody>
                {list.data?.items.map((p) => (
                  <tr key={p.id} className="is-link" onClick={() => nav(`/problems/${p.number}`)}>
                    <td>
                      <PriorityTag priority={p.priority} />
                    </td>
                    <td style={{ maxWidth: 0, width: "48%" }}>
                      <div className="ticket-cell">
                        <Link to={`/problems/${p.number}`} className="ticket-cell__title" onClick={(e) => e.stopPropagation()}>
                          {p.title}
                        </Link>
                        <div className="ticket-cell__meta">
                          <span className="mono">{p.ref}</span>
                          {p.ci ? <span>{p.ci.name}</span> : null}
                        </div>
                      </div>
                    </td>
                    <td>
                      <Badge tone={PROBLEM_STATUS[p.status].tone} dot>
                        {PROBLEM_STATUS[p.status].label}
                      </Badge>
                    </td>
                    <td className="num">{p.incident_count || <span className="faint">0</span>}</td>
                    <td>
                      {p.assignee ? (
                        <span className="row" style={{ gap: 6 }}>
                          <Avatar name={p.assignee.name} size="sm" />
                          {p.assignee.name.split(" ")[0]}
                        </span>
                      ) : (
                        <span className="faint">Nobody yet</span>
                      )}
                    </td>
                    <td className="muted num" style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      {ago(p.updated_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table></div>
        )}
      </section>
      <NewProblem open={adding} onOpenChange={setAdding} />
    </div>
  );
}
