import { Buildings, Plus } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del, get, patch, post, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, SkeletonRows, useToast } from "../../ui";

type Dept = Schemas["DepartmentOut"];

function DeptDialog({ dept, onClose }: { dept: Dept | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const f = useForm({ name: dept?.name ?? "", cost_centre: dept?.cost_centre ?? "" });
  const done = (msg: string) => {
    qc.invalidateQueries({ queryKey: ["departments"] });
    toast(msg);
    onClose();
  };
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.values.name, cost_centre: f.values.cost_centre || null };
      return dept ? patch<Dept>(`/departments/${dept.id}`, body) : post<Dept>("/departments", body);
    },
    onSuccess: (d) => done(`Saved ${d.name}`),
    onError: f.fail,
  });
  const remove = useMutation({
    mutationFn: () => del(`/departments/${dept!.id}`),
    onSuccess: () => done(`Removed ${dept!.name}`),
    onError: (e: Error) => f.setFormError(e.message),
  });
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && onClose()}
      title={dept ? `Edit ${dept.name}` : "New department"}
      footer={
        <>
          {dept ? (
            <Button variant="danger" style={{ marginRight: "auto" }} onClick={() => remove.mutate()} busy={remove.isPending}>
              Remove
            </Button>
          ) : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={() => save.mutate()} busy={save.isPending}>
            Save
          </Button>
        </>
      }
    >
      <Field label="Name" error={f.errors.name}>
        {(id) => <Input id={id} value={f.values.name} onChange={(e) => f.set("name", e.target.value)} autoFocus />}
      </Field>
      <Field label="Cost centre" hint="Used to split IT spend in the money view." error={f.errors.cost_centre}>
        {(id) => <Input id={id} className="mono" value={f.values.cost_centre} onChange={(e) => f.set("cost_centre", e.target.value)} placeholder="FIN-100" />}
      </Field>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

export default function Departments() {
  const list = useQuery({ queryKey: ["departments"], queryFn: () => get<Dept[]>("/departments") });
  const [editing, setEditing] = useState<Dept | null | undefined>(undefined);
  return (
    <div className="page page--narrow">
      <PageHead
        title="Departments"
        sub="Departments and their cost centres. Devices, licences and spend roll up to them."
        actions={
          <Button variant="primary" onClick={() => setEditing(null)}>
            <Plus size={15} weight="bold" /> New department
          </Button>
        }
      />
      <section className="panel">
        {list.error ? <ErrorNote error={list.error} /> : null}
        <div className="table-wrap"><table className="table">
          <thead>
            <tr>
              <th>Department</th>
              <th>Cost centre</th>
              <th className="t-right">People</th>
            </tr>
          </thead>
          {list.isLoading ? (
            <SkeletonRows cols={3} rows={4} />
          ) : (
            <tbody>
              {list.data?.map((d) => (
                <tr key={d.id} className="is-link" onClick={() => setEditing(d)}>
                  <td style={{ fontWeight: 500 }}>{d.name}</td>
                  <td>{d.cost_centre ? <span className="tag">{d.cost_centre}</span> : <span className="faint">—</span>}</td>
                  <td className="t-right num">{d.people}</td>
                </tr>
              ))}
            </tbody>
          )}
        </table></div>
        {list.data?.length === 0 ? (
          <Empty icon={<Buildings size={28} />} title="No departments yet">
            Add Finance, Operations, Sales and the rest so spend and devices roll up correctly.
          </Empty>
        ) : null}
      </section>
      {editing !== undefined ? <DeptDialog key={editing?.id ?? "new"} dept={editing} onClose={() => setEditing(undefined)} /> : null}
    </div>
  );
}
