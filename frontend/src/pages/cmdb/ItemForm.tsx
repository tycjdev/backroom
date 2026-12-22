import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { get, patch, post, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { CRITICALITY, HARDWARE, SERVICES, STATUS, TYPE_LABEL } from "../../lib/labels";
import { Button, Dialog, Field, Input, Select, Textarea, useToast } from "../../ui";
import { PersonPicker, type PersonOption } from "../../ui/pickers";

type CI = Schemas["CIOut"];

export function ItemForm({ item, kind, onClose }: { item: CI | null; kind: "hardware" | "service"; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const toast = useToast();
  const isHw = item ? HARDWARE.includes(item.ci_type) : kind === "hardware";
  const models = useQuery({ queryKey: ["models"], queryFn: () => get<Schemas["ModelOut"][]>("/models"), enabled: isHw });
  const locations = useQuery({ queryKey: ["locations"], queryFn: () => get<Schemas["LocationOut"][]>("/locations") });
  const vendors = useQuery({ queryKey: ["vendors"], queryFn: () => get<Schemas["VendorOut"][]>("/vendors") });
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => get<Schemas["DepartmentOut"][]>("/departments") });
  const f = useForm({
    ci_type: item?.ci_type ?? (isHw ? "laptop" : "application"),
    name: item?.name ?? "",
    tag: item?.tag ?? "",
    serial: item?.serial ?? "",
    hostname: item?.hostname ?? "",
    model_id: item?.model ? String(item.model.id) : "",
    location_id: item?.location ? String(item.location.id) : "",
    vendor_id: item?.vendor ? String(item.vendor.id) : "",
    department_id: item?.department ? String(item.department.id) : "",
    purchase_date: item?.purchase_date ?? "",
    purchase_cost: item?.purchase_cost ?? "",
    warranty_end: item?.warranty_end ?? "",
    refresh_due: item?.refresh_due ?? "",
    criticality: item?.criticality ?? (isHw ? "" : "medium"),
    status: item?.status ?? "",
    description: item?.description ?? "",
    owner: (item?.owner ? { id: item.owner.id, label: item.owner.name } : null) as PersonOption | null,
  });
  const v = f.values;
  const num = (s: string) => (s ? Number(s) : null);
  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        name: v.name || null,
        location_id: num(v.location_id),
        vendor_id: num(v.vendor_id),
        department_id: num(v.department_id),
        description: v.description || null,
      };
      if (isHw) {
        Object.assign(body, {
          tag: v.tag || null,
          serial: v.serial || null,
          hostname: v.hostname || null,
          model_id: num(v.model_id),
          purchase_date: v.purchase_date || null,
          purchase_cost: v.purchase_cost || null,
          warranty_end: v.warranty_end || null,
        });
        if (item && v.refresh_due !== (item.refresh_due ?? "")) body.refresh_due = v.refresh_due || null;
      } else {
        Object.assign(body, { criticality: v.criticality || null, owner_id: v.owner?.id ?? null, hostname: v.hostname || null });
      }
      if (item && v.status && v.status !== item.status) body.status = v.status;
      return item ? patch<CI>(`/items/${item.id}`, body) : post<CI>("/items", { ...body, ci_type: v.ci_type, status: v.status || undefined });
    },
    onSuccess: (ci) => {
      qc.invalidateQueries({ queryKey: ["items"] });
      qc.invalidateQueries({ queryKey: ["item", ci.id] });
      toast(item ? `Saved ${ci.name}` : `Added ${ci.name}`);
      onClose();
      if (!item) nav(`/items/${ci.id}`);
    },
    onError: f.fail,
  });
  const types = isHw ? HARDWARE : SERVICES;
  const statusChoices = item
    ? Object.keys(STATUS).filter((s) => (isHw ? s !== "in_use" || item.status === "in_use" : !["in_stock", "in_repair"].includes(s)))
    : isHw
      ? ["in_stock", "planned", "in_repair"]
      : ["in_use", "planned"];
  const modelsForType = models.data?.filter((m) => m.ci_type === v.ci_type) ?? [];
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={item ? `Edit ${item.name}` : isHw ? "Add a device" : "Add an application or service"}
      wide
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}>
            {item ? "Save" : "Add"}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label="Type" error={f.errors.ci_type}>
          {(id) => (
            <Select id={id} value={v.ci_type} disabled={!!item} onChange={(e) => { f.set("ci_type", e.target.value); f.set("model_id", ""); }}>
              {types.map((t) => (
                <option key={t} value={t}>
                  {TYPE_LABEL[t]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Status" error={f.errors.status}>
          {(id) => (
            <Select id={id} value={v.status || statusChoices[0]} onChange={(e) => f.set("status", e.target.value)}>
              {statusChoices.map((s) => (
                <option key={s} value={s}>
                  {STATUS[s].label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {isHw ? (
          <>
            <Field label="Model" hint={modelsForType.length ? undefined : "Add models under Lists."} error={f.errors.model_id}>
              {(id) => (
                <Select id={id} value={v.model_id} onChange={(e) => f.set("model_id", e.target.value)}>
                  <option value="">No model</option>
                  {modelsForType.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.manufacturer} {m.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Name" hint="Leave empty to use the model name." error={f.errors.name}>
              {(id) => <Input id={id} value={v.name} onChange={(e) => f.set("name", e.target.value)} />}
            </Field>
            <Field label="Asset tag" error={f.errors.tag}>
              {(id) => <Input id={id} className="mono" value={v.tag} onChange={(e) => f.set("tag", e.target.value)} placeholder="TYC-0142" autoFocus={!item} />}
            </Field>
            <Field label="Serial number" error={f.errors.serial}>
              {(id) => <Input id={id} className="mono" value={v.serial} onChange={(e) => f.set("serial", e.target.value)} />}
            </Field>
          </>
        ) : (
          <>
            <Field className="span-2" label="Name" error={f.errors.name}>
              {(id) => <Input id={id} value={v.name} onChange={(e) => f.set("name", e.target.value)} placeholder="Payroll" autoFocus={!item} />}
            </Field>
            <Field label="Criticality" hint="How much the business depends on it." error={f.errors.criticality}>
              {(id) => (
                <Select id={id} value={v.criticality} onChange={(e) => f.set("criticality", e.target.value)}>
                  {Object.entries(CRITICALITY).map(([k, c]) => (
                    <option key={k} value={k}>
                      {c.label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Service owner" error={f.errors.owner_id}>
              {(id) => <PersonPicker id={id} value={v.owner} onChange={(o) => f.set("owner", o)} />}
            </Field>
          </>
        )}
        <Field label="Hostname or URL" error={f.errors.hostname}>
          {(id) => <Input id={id} className="mono" value={v.hostname} onChange={(e) => f.set("hostname", e.target.value)} />}
        </Field>
        <Field label="Location" error={f.errors.location_id}>
          {(id) => (
            <Select id={id} value={v.location_id} onChange={(e) => f.set("location_id", e.target.value)}>
              <option value="">None</option>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Department" hint="Whose budget it counts against." error={f.errors.department_id}>
          {(id) => (
            <Select id={id} value={v.department_id} onChange={(e) => f.set("department_id", e.target.value)}>
              <option value="">None</option>
              {depts.data?.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Vendor" error={f.errors.vendor_id}>
          {(id) => (
            <Select id={id} value={v.vendor_id} onChange={(e) => f.set("vendor_id", e.target.value)}>
              <option value="">None</option>
              {vendors.data?.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {isHw ? (
          <>
            <Field label="Purchase date" error={f.errors.purchase_date}>
              {(id) => <Input id={id} type="date" value={v.purchase_date} onChange={(e) => f.set("purchase_date", e.target.value)} />}
            </Field>
            <Field label="Purchase cost" error={f.errors.purchase_cost}>
              {(id) => <Input id={id} inputMode="decimal" className="num" value={v.purchase_cost} onChange={(e) => f.set("purchase_cost", e.target.value)} />}
            </Field>
            <Field label="Warranty ends" error={f.errors.warranty_end}>
              {(id) => <Input id={id} type="date" value={v.warranty_end} onChange={(e) => f.set("warranty_end", e.target.value)} />}
            </Field>
            <Field label="Refresh due" hint={item ? "Set from the model's refresh cycle unless you change it." : "Worked out from the model and purchase date."} error={f.errors.refresh_due}>
              {(id) => <Input id={id} type="date" value={v.refresh_due} disabled={!item} onChange={(e) => f.set("refresh_due", e.target.value)} />}
            </Field>
          </>
        ) : null}
        <Field className="span-2" label="Notes" error={f.errors.description}>
          {(id) => <Textarea id={id} rows={3} value={v.description} onChange={(e) => f.set("description", e.target.value)} />}
        </Field>
      </div>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}
