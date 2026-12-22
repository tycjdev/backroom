import { ArrowDown, ArrowUp, Plus, Trash } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, post, put, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { PRIORITY } from "../../lib/desk";
import { Badge, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, Select, useToast } from "../../ui";
import { CATALOGUE_ICONS, catalogueIcon } from "../portal/Portal";
import type { FormFieldDef } from "../portal/RequestItem";

type Item = Schemas["CatalogueOut"];
const FIELD_TYPES: Record<string, string> = {
  text: "Short text",
  textarea: "Long text",
  date: "Date",
  select: "Choice",
  checkbox: "Tick box",
  number: "Number",
  person: "Person",
};

function keyFrom(label: string, taken: string[]) {
  let base = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 36) || "field";
  if (!/^[a-z]/.test(base)) base = `f_${base}`;
  let k = base;
  let i = 2;
  while (taken.includes(k)) k = `${base}_${i++}`;
  return k;
}

function Editor({ item, open, onOpenChange }: { item: Item | null; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups"), enabled: open });
  const f = useForm({
    name: item?.name ?? "",
    summary: item?.summary ?? "",
    icon: item?.icon ?? "package",
    group_id: item?.group_id ? String(item.group_id) : "",
    priority: item?.priority ?? "p4",
    active: item?.active ?? true,
  });
  const [fields, setFields] = useState<(FormFieldDef & { optionsText?: string })[]>(
    ((item?.form ?? []) as unknown as FormFieldDef[]).map((x) => ({ ...x, optionsText: (x.options ?? []).join(", ") })),
  );
  const [busy, setBusy] = useState(false);
  const v = f.values;
  const setField = (i: number, patchObj: Partial<FormFieldDef & { optionsText?: string }>) =>
    setFields(fields.map((x, j) => (j === i ? { ...x, ...patchObj } : x)));
  const move = (i: number, d: number) => {
    const next = [...fields];
    const [x] = next.splice(i, 1);
    next.splice(i + d, 0, x);
    setFields(next);
  };

  const save = async () => {
    setBusy(true);
    try {
      const body = {
        name: v.name,
        summary: v.summary || null,
        icon: v.icon,
        group_id: v.group_id ? Number(v.group_id) : null,
        priority: v.priority,
        active: v.active,
        sort: item?.sort ?? 100,
        form: fields.map((x) => ({
          key: x.key,
          label: x.label,
          type: x.type,
          required: !!x.required,
          help: x.help || null,
          options: x.type === "select" ? (x.optionsText ?? "").split(",").map((s) => s.trim()).filter(Boolean) : [],
        })),
      };
      if (item) await put(`/catalogue/${item.id}`, body);
      else await post("/catalogue", body);
      qc.invalidateQueries({ queryKey: ["catalogue"] });
      toast(item ? "Saved" : "Added to the portal");
      onOpenChange(false);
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
      title={item ? `Edit ${item.name}` : "Add something people can request"}
      description="It shows on the portal's Get help page. Requests go to the group you pick, with the answers laid out for the agent."
      footer={
        <>
          {f.formError ? <span className="field__error" style={{ marginRight: "auto" }}>{f.formError}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={save} busy={busy} disabled={!v.name.trim()}>
            Save
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label="Name" error={f.errors.name}>
          {(id) => <Input id={id} value={v.name} onChange={(e) => f.set("name", e.target.value)} placeholder="New starter laptop" />}
        </Field>
        <Field label="Icon">
          {() => (
            <div className="icon-pick" role="radiogroup" aria-label="Icon">
              {Object.entries(CATALOGUE_ICONS).map(([k, I]) => (
                <button key={k} type="button" role="radio" aria-checked={v.icon === k} aria-label={k} className={v.icon === k ? "is-on" : ""} onClick={() => f.set("icon", k)}>
                  <I size={17} />
                </button>
              ))}
            </div>
          )}
        </Field>
        <div className="span-2">
          <Field label="One line for the portal" error={f.errors.summary}>
            {(id) => <Input id={id} value={v.summary} onChange={(e) => f.set("summary", e.target.value)} placeholder="Laptop, accounts and access for someone joining" />}
          </Field>
        </div>
        <Field label="Goes to">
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
        <Field label="Priority">
          {(id) => (
            <Select id={id} value={v.priority} onChange={(e) => f.set("priority", e.target.value)}>
              {Object.entries(PRIORITY).map(([k, p]) => (
                <option key={k} value={k}>
                  {p.label} · {p.long}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>

      <div className="builder">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
          <span className="field__label">Questions</span>
          <Button
            size="sm"
            onClick={() => setFields([...fields, { key: keyFrom("Question", fields.map((x) => x.key)), label: "", type: "text", required: false }])}
          >
            <Plus size={13} /> Add a question
          </Button>
        </div>
        {fields.length === 0 ? <div className="quiet-box">No questions. People can still add details in their own words.</div> : null}
        {f.errors.form ? <div className="field__error">{f.errors.form}</div> : null}
        {fields.map((x, i) => (
          <div key={i} className="builder__row">
            <Input
              value={x.label}
              placeholder="Question"
              aria-label="Question"
              onChange={(e) => setField(i, { label: e.target.value, key: item && x.label ? x.key : keyFrom(e.target.value, fields.filter((_, j) => j !== i).map((y) => y.key)) })}
            />
            <Select value={x.type} onChange={(e) => setField(i, { type: e.target.value })} aria-label="Answer type">
              {Object.entries(FIELD_TYPES).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
            <label className="check">
              <input type="checkbox" checked={!!x.required} onChange={(e) => setField(i, { required: e.target.checked })} disabled={x.type === "checkbox"} />
              Required
            </label>
            <span className="row" style={{ gap: 2 }}>
              <Button variant="ghost" size="sm" icon aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)}>
                <ArrowUp size={13} />
              </Button>
              <Button variant="ghost" size="sm" icon aria-label="Move down" disabled={i === fields.length - 1} onClick={() => move(i, 1)}>
                <ArrowDown size={13} />
              </Button>
              <Button variant="ghost" size="sm" icon aria-label="Remove question" onClick={() => setFields(fields.filter((_, j) => j !== i))}>
                <Trash size={13} />
              </Button>
            </span>
            {x.type === "select" ? (
              <Input
                className="builder__opts"
                value={x.optionsText ?? ""}
                onChange={(e) => setField(i, { optionsText: e.target.value })}
                placeholder="Choices, separated by commas: Windows, macOS"
                aria-label="Choices"
              />
            ) : null}
          </div>
        ))}
        <label className="check" style={{ marginTop: 14 }}>
          <input type="checkbox" checked={v.active} onChange={(e) => f.set("active", e.target.checked)} />
          Show on the portal
        </label>
      </div>
    </Dialog>
  );
}

export default function Catalogue() {
  const list = useQuery({ queryKey: ["catalogue", "all"], queryFn: () => get<Item[]>("/catalogue", { include_inactive: true }) });
  const [editing, setEditing] = useState<Item | null | "new">(null);
  return (
    <div className="page">
      <PageHead
        title="Request catalogue"
        sub="The things people can ask for in the portal, and the questions each one asks."
        actions={
          <Button variant="primary" onClick={() => setEditing("new")}>
            <Plus size={15} weight="bold" /> Add item
          </Button>
        }
      />
      {list.error ? <ErrorNote error={list.error} /> : null}
      {list.data && !list.data.length ? (
        <section className="panel">
          <Empty title="Nothing to request yet" action={<Button onClick={() => setEditing("new")}>Add the first item</Button>}>
            Start with what people ask for most: a laptop for a new starter, access to a shared folder, a software licence.
          </Empty>
        </section>
      ) : (
        <div className="cat-grid">
          {list.data?.map((c) => {
            const I = catalogueIcon(c.icon);
            return (
              <button key={c.id} className={`cat-card ${c.active ? "" : "is-off"}`} onClick={() => setEditing(c)}>
                <span className="ask__icon">
                  <I size={20} />
                </span>
                <span className="cat-card__body">
                  <span className="cat-card__name">{c.name}</span>
                  {c.summary ? <span className="cat-card__sub">{c.summary}</span> : null}
                  <span className="cat-card__meta">
                    <span className={`pri pri--${c.priority}`}>{PRIORITY[c.priority].label}</span>
                    <span>{c.form.length ? `${c.form.length} question${c.form.length === 1 ? "" : "s"}` : "No questions"}</span>
                    {!c.active ? <Badge>Hidden</Badge> : null}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      )}
      {editing ? (
        <Editor key={editing === "new" ? "new" : editing.id} item={editing === "new" ? null : editing} open onOpenChange={(v) => !v && setEditing(null)} />
      ) : null}
    </div>
  );
}
