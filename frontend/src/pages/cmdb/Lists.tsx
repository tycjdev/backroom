import * as Tabs from "@radix-ui/react-tabs";
import { Plus } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { get, patch, post } from "../../api/client";
import { useSession } from "../../app/session";
import { useForm } from "../../app/useForm";
import { money } from "../../lib/format";
import { HARDWARE, LOCATION_KIND, TYPE_LABEL } from "../../lib/labels";
import { Button, Dialog, Empty, Field, Input, PageHead, Select, Textarea, useToast } from "../../ui";

type Kind = "locations" | "models" | "vendors" | "products";
type Row = Record<string, unknown> & { id: number };

const DEFS: Record<Kind, { title: string; singular: string; fields: { key: string; label: string; type?: "select" | "number" | "textarea"; options?: Record<string, string>; hint?: string; span?: boolean }[]; columns: { key: string; label: string; render?: (r: Row) => React.ReactNode }[] }> = {
  locations: {
    title: "Locations",
    singular: "location",
    fields: [
      { key: "name", label: "Name" },
      { key: "kind", label: "Kind", type: "select", options: LOCATION_KIND },
      { key: "address", label: "Address", span: true },
    ],
    columns: [
      { key: "name", label: "Name" },
      { key: "kind", label: "Kind", render: (r) => LOCATION_KIND[String(r.kind)] },
      { key: "address", label: "Address" },
      { key: "items", label: "Items" },
    ],
  },
  models: {
    title: "Models",
    singular: "model",
    fields: [
      { key: "manufacturer", label: "Manufacturer" },
      { key: "name", label: "Model" },
      { key: "ci_type", label: "Type", type: "select", options: Object.fromEntries(HARDWARE.map((h) => [h, TYPE_LABEL[h]])) },
      { key: "refresh_months", label: "Replace after (months)", type: "number", hint: "Sets each device's refresh date." },
      { key: "unit_cost", label: "Replacement price", type: "number", hint: "Used in the replacement forecast." },
    ],
    columns: [
      { key: "manufacturer", label: "Manufacturer" },
      { key: "name", label: "Model" },
      { key: "ci_type", label: "Type", render: (r) => TYPE_LABEL[String(r.ci_type)] },
      { key: "refresh_months", label: "Refresh", render: (r) => `${r.refresh_months} months` },
      { key: "unit_cost", label: "Price", render: (r) => (r.unit_cost ? money(String(r.unit_cost)) : "—") },
      { key: "items", label: "Items" },
    ],
  },
  vendors: {
    title: "Vendors",
    singular: "vendor",
    fields: [
      { key: "name", label: "Name" },
      { key: "website", label: "Website" },
      { key: "contact_name", label: "Contact" },
      { key: "contact_email", label: "Contact email" },
      { key: "contact_phone", label: "Contact phone" },
      { key: "notes", label: "Notes", type: "textarea", span: true },
    ],
    columns: [
      { key: "name", label: "Name" },
      { key: "contact_name", label: "Contact" },
      { key: "contact_email", label: "Email" },
      { key: "contact_phone", label: "Phone" },
    ],
  },
  products: {
    title: "Products",
    singular: "product",
    fields: [
      { key: "publisher", label: "Publisher" },
      { key: "name", label: "Product" },
      { key: "match_pattern", label: "Installed-software match", hint: "Text that names this product in the agent's software list, e.g. microsoft 365.", span: true },
    ],
    columns: [
      { key: "publisher", label: "Publisher" },
      { key: "name", label: "Product" },
      { key: "match_pattern", label: "Matches", render: (r) => (r.match_pattern ? <span className="tag">{String(r.match_pattern)}</span> : "—") },
    ],
  },
};

function EditDialog({ kind, row, onClose }: { kind: Kind; row: Row | null; onClose: () => void }) {
  const def = DEFS[kind];
  const qc = useQueryClient();
  const toast = useToast();
  const initial = Object.fromEntries(def.fields.map((fd) => [fd.key, row?.[fd.key] == null ? (fd.type === "select" ? Object.keys(fd.options!)[0] : fd.key === "refresh_months" ? "48" : "") : String(row[fd.key])]));
  const f = useForm(initial as Record<string, string>);
  const m = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {};
      for (const fd of def.fields) {
        const val = f.values[fd.key];
        body[fd.key] = val === "" ? null : fd.type === "number" && fd.key === "refresh_months" ? Number(val) : val;
      }
      return row ? patch(`/${kind}/${row.id}`, body) : post(`/${kind}`, body);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [kind] });
      toast(`Saved ${def.singular}`);
      onClose();
    },
    onError: f.fail,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={row ? `Edit ${def.singular}` : `New ${def.singular}`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={m.isPending} onClick={() => m.mutate()}>
            Save
          </Button>
        </>
      }
    >
      <div className="form-grid">
        {def.fields.map((fd) => (
          <Field key={fd.key} className={fd.span ? "span-2" : undefined} label={fd.label} hint={fd.hint} error={f.errors[fd.key]}>
            {(id) =>
              fd.type === "select" ? (
                <Select id={id} value={f.values[fd.key]} onChange={(e) => f.set(fd.key, e.target.value)} disabled={kind === "models" && fd.key === "ci_type" && !!row && Number(row.items) > 0}>
                  {Object.entries(fd.options!).map(([k, l]) => (
                    <option key={k} value={k}>
                      {l}
                    </option>
                  ))}
                </Select>
              ) : fd.type === "textarea" ? (
                <Textarea id={id} rows={2} value={f.values[fd.key]} onChange={(e) => f.set(fd.key, e.target.value)} />
              ) : (
                <Input id={id} inputMode={fd.type === "number" ? "decimal" : undefined} value={f.values[fd.key]} onChange={(e) => f.set(fd.key, e.target.value)} />
              )
            }
          </Field>
        ))}
      </div>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

function ListTab({ kind }: { kind: Kind }) {
  const def = DEFS[kind];
  const { can } = useSession();
  const [editing, setEditing] = useState<Row | null | undefined>(undefined);
  const q = useQuery({ queryKey: [kind], queryFn: () => get<Row[]>(`/${kind}`) });
  return (
    <section className="panel">
      <div className="panel__head">
        <span className="muted" style={{ flex: 1 }}>
          {q.data ? `${q.data.length} ${def.title.toLowerCase()}` : ""}
        </span>
        {can("agent") ? (
          <Button size="sm" variant="primary" onClick={() => setEditing(null)}>
            <Plus size={14} weight="bold" /> New {def.singular}
          </Button>
        ) : null}
      </div>
      <div className="table-wrap"><table className="table">
        <thead>
          <tr>
            {def.columns.map((c) => (
              <th key={c.key}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {q.data?.map((r) => (
            <tr key={r.id} className={can("agent") ? "is-link" : undefined} onClick={() => can("agent") && setEditing(r)}>
              {def.columns.map((c, i) => (
                <td key={c.key} style={i === 0 ? { fontWeight: 500 } : undefined} className={i === 0 ? undefined : "muted"}>
                  {c.render ? c.render(r) : r[c.key] == null || r[c.key] === "" ? "—" : String(r[c.key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table></div>
      {q.data?.length === 0 ? <Empty title={`No ${def.title.toLowerCase()} yet`} /> : null}
      {editing !== undefined ? <EditDialog kind={kind} row={editing} onClose={() => setEditing(undefined)} /> : null}
    </section>
  );
}

export default function Lists() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Kind) || "locations";
  return (
    <div className="page">
      <PageHead title="Lists" sub="The locations, models, vendors and products that devices and licences point to." />
      <Tabs.Root value={tab} onValueChange={(v) => setParams({ tab: v }, { replace: true })}>
        <Tabs.List className="tabs__list">
          {(Object.keys(DEFS) as Kind[]).map((k) => (
            <Tabs.Trigger key={k} className="tabs__trigger" value={k}>
              {DEFS[k].title}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        {(Object.keys(DEFS) as Kind[]).map((k) => (
          <Tabs.Content key={k} value={k}>
            <ListTab kind={k} />
          </Tabs.Content>
        ))}
      </Tabs.Root>
    </div>
  );
}
