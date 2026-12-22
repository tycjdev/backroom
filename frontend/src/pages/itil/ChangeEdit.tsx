import { ArrowLeft, Warning, X } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { get, patch, post, type Page, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { useSession } from "../../app/session";
import { CHANGE_TYPE, fromLocalInput, RISK, toLocalInput } from "../../lib/itil";
import { TYPE_LABEL } from "../../lib/labels";
import { Button, Field, Input, PageHead, Select, Textarea } from "../../ui";
import { ItemPicker, type PersonOption } from "../../ui/pickers";

type Change = Schemas["ChangeOut"];

export default function ChangeEdit() {
  const { number } = useParams();
  const isNew = !number;
  const [params] = useSearchParams();
  const problemNumber = params.get("problem");
  const nav = useNavigate();
  const qc = useQueryClient();
  const { me } = useSession();
  const existing = useQuery({ queryKey: ["change", Number(number)], queryFn: () => get<Change>(`/changes/${number}`), enabled: !isNew });
  const problem = useQuery({ queryKey: ["problem", Number(problemNumber)], queryFn: () => get<Schemas["ProblemOut"]>(`/problems/${problemNumber}`), enabled: !!problemNumber });
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups") });
  const agents = useQuery({ queryKey: ["users", "agents-only"], queryFn: () => get<Page<Schemas["UserOut"]>>("/users", { role: "agent", limit: 200 }) });
  const f = useForm({
    title: "",
    change_type: "normal",
    risk: "medium",
    reason: "",
    plan: "",
    test_plan: "",
    backout: "",
    start: "",
    end: "",
    assignee_id: String(me.id),
    group_id: "",
  });
  const [items, setItems] = useState<{ id: number; label: string; sub?: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const v = f.values;

  useEffect(() => {
    const c = existing.data;
    if (!c) return;
    f.reset({
      title: c.title,
      change_type: c.change_type,
      risk: c.risk,
      reason: c.reason,
      plan: c.plan,
      test_plan: c.test_plan,
      backout: c.backout,
      start: toLocalInput(c.planned_start),
      end: toLocalInput(c.planned_end),
      assignee_id: c.assignee ? String(c.assignee.id) : "",
      group_id: c.group ? String(c.group.id) : "",
    });
    setItems(c.items.map((i) => ({ id: i.id, label: i.name, sub: TYPE_LABEL[i.ci_type] })));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [existing.data]);
  useEffect(() => {
    const pr = problem.data;
    if (!pr || !isNew) return;
    f.reset({ ...v, title: `Fix: ${pr.title}`, reason: `Permanent fix for ${pr.ref}.${pr.root_cause ? `\n\nRoot cause: ${pr.root_cause}` : ""}` });
    if (pr.ci) setItems([{ id: pr.ci.id, label: pr.ci.name, sub: TYPE_LABEL[pr.ci.ci_type] }]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [problem.data]);

  const approved = existing.data && ["approved", "awaiting_approval"].includes(existing.data.status);

  const save = async () => {
    setBusy(true);
    try {
      const body = {
        title: v.title,
        change_type: v.change_type,
        risk: v.risk,
        reason: v.reason,
        plan: v.plan,
        test_plan: v.test_plan,
        backout: v.backout,
        planned_start: fromLocalInput(v.start),
        planned_end: fromLocalInput(v.end),
        assignee_id: v.assignee_id ? Number(v.assignee_id) : null,
        group_id: v.group_id ? Number(v.group_id) : null,
        ci_ids: items.map((i) => i.id),
        ...(isNew && problemNumber ? { problem_number: Number(problemNumber) } : {}),
      };
      const c = isNew ? await post<Change>("/changes", body) : await patch<Change>(`/changes/${number}`, body);
      qc.invalidateQueries({ queryKey: ["changes"] });
      qc.invalidateQueries({ queryKey: ["change", c.number] });
      nav(`/changes/${c.number}`);
    } catch (e) {
      f.fail(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page page--narrow">
      <Link to={isNew ? "/changes" : `/changes/${number}`} className="crumbs__back">
        <ArrowLeft size={14} /> {isNew ? "Changes" : existing.data?.ref}
      </Link>
      <PageHead title={isNew ? "Plan a change" : `Edit ${existing.data?.ref ?? ""}`} sub={problem.data ? `For ${problem.data.ref}: ${problem.data.title}` : "Say what you'll change, when, and how you'd undo it."} />
      {approved ? (
        <div className="warn-box" style={{ marginBottom: 16 }}>
          <Warning size={16} weight="fill" />
          Changing the window, risk, plan, backout or items sends this back to its approvers.
        </div>
      ) : null}
      <div className="stack" style={{ gap: 18 }}>
        <Field label="Title" error={f.errors.title}>
          {(id) => <Input id={id} value={v.title} onChange={(e) => f.set("title", e.target.value)} placeholder="Add an index to the ERP ledger table" autoFocus={isNew} />}
        </Field>
        <div className="type-pick" role="radiogroup" aria-label="Type">
          {Object.entries(CHANGE_TYPE).map(([k, t]) => (
            <button key={k} role="radio" aria-checked={v.change_type === k} className={`choice ${v.change_type === k ? "is-on" : ""}`} onClick={() => f.set("change_type", k)}>
              <span className="choice__dot" />
              <span>
                <span className="choice__label">{t.label}</span>
                <span className="choice__sub">{t.hint}</span>
              </span>
            </button>
          ))}
        </div>
        <div className="form-grid">
          <Field label="Starts" error={f.errors.planned_start}>
            {(id) => <Input id={id} type="datetime-local" value={v.start} onChange={(e) => f.set("start", e.target.value)} />}
          </Field>
          <Field label="Ends" error={f.errors.planned_end}>
            {(id) => <Input id={id} type="datetime-local" value={v.end} onChange={(e) => f.set("end", e.target.value)} />}
          </Field>
          <Field label="Risk">
            {(id) => (
              <Select id={id} value={v.risk} onChange={(e) => f.set("risk", e.target.value)}>
                {Object.entries(RISK).map(([k, r]) => (
                  <option key={k} value={k}>
                    {r.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Owner" error={f.errors.assignee_id}>
            {(id) => (
              <Select id={id} value={v.assignee_id} onChange={(e) => f.set("assignee_id", e.target.value)}>
                <option value="">Nobody yet</option>
                {agents.data?.items.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Group">
            {(id) => (
              <Select id={id} value={v.group_id} onChange={(e) => f.set("group_id", e.target.value)}>
                <option value="">No group</option>
                {groups.data?.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label="What it touches" hint="The servers, apps and devices you'll change. Backroom works out what relies on them." error={f.errors.ci_ids}>
          {(id) => (
            <div className="stack" style={{ gap: 8 }}>
              <ItemPicker
                id={id}
                value={null as PersonOption | null}
                onChange={(o) => o && !items.some((i) => i.id === o.id) && setItems([...items, o])}
                placeholder="Add an item"
              />
              {items.length ? (
                <div className="files" style={{ marginTop: 0 }}>
                  {items.map((i) => (
                    <span key={i.id} className="file-chip">
                      <span className="file-chip__name">{i.label}</span>
                      {i.sub ? <span className="faint">{i.sub}</span> : null}
                      <button className="file-chip__x" aria-label={`Remove ${i.label}`} onClick={() => setItems(items.filter((x) => x.id !== i.id))}>
                        <X size={11} />
                      </button>
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
          )}
        </Field>
        <Field label="Why" error={f.errors.reason}>
          {(id) => <Textarea id={id} rows={3} value={v.reason} onChange={(e) => f.set("reason", e.target.value)} placeholder="Month-end reports time out. See PRB-101." />}
        </Field>
        <Field label="Plan" hint="The steps, in order. Markdown works." error={f.errors.plan}>
          {(id) => <Textarea id={id} rows={5} value={v.plan} onChange={(e) => f.set("plan", e.target.value)} />}
        </Field>
        <Field label="How you'll check it worked" error={f.errors.test_plan}>
          {(id) => <Textarea id={id} rows={3} value={v.test_plan} onChange={(e) => f.set("test_plan", e.target.value)} />}
        </Field>
        <Field label="How you'd undo it" hint={v.change_type === "standard" ? "Optional for standard changes." : undefined} error={f.errors.backout}>
          {(id) => <Textarea id={id} rows={3} value={v.backout} onChange={(e) => f.set("backout", e.target.value)} />}
        </Field>
        {f.formError ? <div className="field__error">{f.formError}</div> : null}
        <div className="row" style={{ gap: 8 }}>
          <Button variant="primary" onClick={save} busy={busy} disabled={v.title.trim().length < 3}>
            {isNew ? "Save draft" : "Save"}
          </Button>
          <span className="faint" style={{ fontSize: "var(--text-sm)" }}>
            {isNew ? "You send it for approval from the next page." : ""}
          </span>
        </div>
      </div>
    </div>
  );
}
