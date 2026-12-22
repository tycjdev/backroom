import { Certificate, DownloadSimple, MagnifyingGlass, Plus } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { get, post, put, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { useForm } from "../../app/useForm";
import { money } from "../../lib/format";
import { BILLING, LICENCE_TYPE } from "../../lib/labels";
import { Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, Select, SkeletonRows, Textarea, useToast } from "../../ui";
import { PersonPicker, useDebounced, type PersonOption } from "../../ui/pickers";
import { DueDate } from "./Items";

type Licence = Schemas["LicenceOut"];

export function Usage({ used, total }: { used: number; total: number | null }) {
  if (total === null) return <span className="muted num">{used} in use · site-wide</span>;
  const pct = total ? Math.min(100, (used / total) * 100) : 0;
  const tone = used > total ? "over" : pct >= 90 ? "high" : pct < 60 ? "low" : "";
  return (
    <div className="usage">
      <div className={`usage__bar ${tone}`}>
        <span style={{ width: `${pct}%` }} />
      </div>
      <span className="num usage__text">
        {used} / {total}
      </span>
    </div>
  );
}

export function LicenceForm({ licence, onClose }: { licence: Licence | null; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const toast = useToast();
  const products = useQuery({ queryKey: ["products"], queryFn: () => get<Schemas["ProductOut"][]>("/products") });
  const vendors = useQuery({ queryKey: ["vendors"], queryFn: () => get<Schemas["VendorOut"][]>("/vendors") });
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => get<Schemas["DepartmentOut"][]>("/departments") });
  const f = useForm({
    product_id: licence ? String(licence.product.id) : "",
    vendor_id: licence?.vendor ? String(licence.vendor.id) : "",
    name: licence?.name ?? "",
    licence_type: licence?.licence_type ?? "per_user",
    billing: licence?.billing ?? "annual",
    seats_total: licence?.seats_total != null ? String(licence.seats_total) : "",
    cost: licence?.cost ?? "",
    start_date: licence?.start_date ?? "",
    renewal_date: licence?.renewal_date ?? "",
    auto_renew: licence?.auto_renew ?? false,
    department_id: licence?.department ? String(licence.department.id) : "",
    owner: (licence?.owner ? { id: licence.owner.id, label: licence.owner.name } : null) as PersonOption | null,
    notes: licence?.notes ?? "",
  });
  const v = f.values;
  const save = useMutation({
    mutationFn: () => {
      const body = {
        product_id: v.product_id ? Number(v.product_id) : null,
        vendor_id: v.vendor_id ? Number(v.vendor_id) : null,
        name: v.name,
        licence_type: v.licence_type,
        billing: v.billing,
        seats_total: v.licence_type === "site" || v.seats_total === "" ? null : Number(v.seats_total),
        cost: v.cost || "0",
        start_date: v.start_date || null,
        renewal_date: v.renewal_date || null,
        auto_renew: v.auto_renew,
        owner_id: v.owner?.id ?? null,
        department_id: v.department_id ? Number(v.department_id) : null,
        notes: v.notes || null,
      };
      return licence ? put<Licence>(`/licences/${licence.id}`, body) : post<Licence>("/licences", body);
    },
    onSuccess: (l) => {
      qc.invalidateQueries({ queryKey: ["licences"] });
      qc.invalidateQueries({ queryKey: ["licence", l.id] });
      toast(licence ? `Saved ${l.name}` : `Added ${l.name}`);
      onClose();
      if (!licence) nav(`/licences/${l.id}`);
    },
    onError: f.fail,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={licence ? `Edit ${licence.name}` : "Add a licence"}
      wide
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}>
            {licence ? "Save" : "Add licence"}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label="Product" hint={products.data?.length ? undefined : "Add products under Lists first."} error={f.errors.product_id}>
          {(id) => (
            <Select id={id} value={v.product_id} onChange={(e) => f.set("product_id", e.target.value)}>
              <option value="">Choose a product</option>
              {products.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.publisher} {p.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Name of this purchase" error={f.errors.name}>
          {(id) => <Input id={id} value={v.name} onChange={(e) => f.set("name", e.target.value)} placeholder="Microsoft 365 E3, yearly" />}
        </Field>
        <Field label="Who it's licensed to" error={f.errors.licence_type}>
          {(id) => (
            <Select id={id} value={v.licence_type} onChange={(e) => f.set("licence_type", e.target.value)} disabled={!!licence && licence.seats_used > 0}>
              {Object.entries(LICENCE_TYPE).map(([k, l]) => (
                <option key={k} value={k}>
                  {l}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Seats bought" error={f.errors.seats_total || f.errors[""]}>
          {(id) => (
            <Input id={id} inputMode="numeric" className="num" value={v.licence_type === "site" ? "" : v.seats_total} disabled={v.licence_type === "site"}
              placeholder={v.licence_type === "site" ? "Unlimited" : "25"} onChange={(e) => f.set("seats_total", e.target.value.replace(/\D/g, ""))} />
          )}
        </Field>
        <Field label="Billing" error={f.errors.billing}>
          {(id) => (
            <Select id={id} value={v.billing} onChange={(e) => f.set("billing", e.target.value)}>
              {Object.entries(BILLING).map(([k, l]) => (
                <option key={k} value={k}>
                  {l}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={v.billing === "monthly" ? "Cost per month" : v.billing === "annual" ? "Cost per year" : "Cost"} hint="For all seats together." error={f.errors.cost}>
          {(id) => <Input id={id} inputMode="decimal" className="num" value={v.cost} onChange={(e) => f.set("cost", e.target.value)} />}
        </Field>
        <Field label="Started" error={f.errors.start_date}>
          {(id) => <Input id={id} type="date" value={v.start_date} onChange={(e) => f.set("start_date", e.target.value)} />}
        </Field>
        <Field label="Renews" error={f.errors.renewal_date}>
          {(id) => <Input id={id} type="date" value={v.renewal_date} onChange={(e) => f.set("renewal_date", e.target.value)} />}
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
        <Field label="Department paying" error={f.errors.department_id}>
          {(id) => (
            <Select id={id} value={v.department_id} onChange={(e) => f.set("department_id", e.target.value)}>
              <option value="">IT-wide</option>
              {depts.data?.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Owner" hint="Who decides on renewal." error={f.errors.owner_id}>
          {(id) => <PersonPicker id={id} value={v.owner} onChange={(o) => f.set("owner", o)} />}
        </Field>
        <Field label=" ">
          {() => (
            <label className="check" style={{ height: 34 }}>
              <input type="checkbox" checked={v.auto_renew} onChange={(e) => f.set("auto_renew", e.target.checked)} /> Renews automatically
            </label>
          )}
        </Field>
        <Field className="span-2" label="Notes" error={f.errors.notes}>
          {(id) => <Textarea id={id} rows={2} value={v.notes} onChange={(e) => f.set("notes", e.target.value)} placeholder="Contract number, reseller, true-up terms" />}
        </Field>
      </div>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

export default function Licences() {
  const nav = useNavigate();
  const { can } = useSession();
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 250);
  const [adding, setAdding] = useState(false);
  const list = useQuery({ queryKey: ["licences", dq], queryFn: () => get<Licence[]>("/licences", { q: dq }) });
  const totals = (list.data ?? []).reduce(
    (acc, l) => ({ yearly: acc.yearly + Number(l.annual_cost), seats: acc.seats + (l.seats_total ?? 0), used: acc.used + (l.seats_total != null ? l.seats_used : 0) }),
    { yearly: 0, seats: 0, used: 0 },
  );
  return (
    <div className="page">
      <PageHead
        title="Licences"
        sub="Software you pay for, who has a seat, and when it renews."
        actions={
          <>
            <Button variant="ghost" onClick={() => (window.location.href = "/api/v1/exports/licences.csv")}>
              <DownloadSimple size={15} /> Export
            </Button>
            {can("agent") ? (
              <Button variant="primary" onClick={() => setAdding(true)}>
                <Plus size={15} weight="bold" /> Add licence
              </Button>
            ) : null}
          </>
        }
      />
      {list.data && list.data.length ? (
        <div className="stats">
          <div className="stat">
            <div className="stat__label">Yearly cost</div>
            <div className="stat__value num">{money(totals.yearly)}</div>
          </div>
          <div className="stat">
            <div className="stat__label">Seats in use</div>
            <div className="stat__value num">
              {totals.used.toLocaleString()} <span className="muted">of {totals.seats.toLocaleString()}</span>
            </div>
          </div>
          <div className="stat">
            <div className="stat__label">Licences</div>
            <div className="stat__value num">{list.data.length}</div>
          </div>
        </div>
      ) : null}
      <section className="panel">
        <div className="toolbar">
          <div className="search">
            <MagnifyingGlass size={15} />
            <Input placeholder="Licence, product or publisher" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search licences" />
          </div>
        </div>
        {list.error ? <ErrorNote error={list.error} /> : null}
        <div className="table-wrap"><table className="table">
          <thead>
            <tr>
              <th>Licence</th>
              <th style={{ width: 220 }}>Seats</th>
              <th>Billing</th>
              <th className="t-right">Per year</th>
              <th>Renews</th>
            </tr>
          </thead>
          {list.isLoading ? (
            <SkeletonRows cols={5} />
          ) : (
            <tbody>
              {list.data?.map((l) => (
                <tr key={l.id} className="is-link" onClick={() => nav(`/licences/${l.id}`)}>
                  <td>
                    <div style={{ fontWeight: 500 }}>{l.name}</div>
                    <div className="muted" style={{ fontSize: "var(--text-sm)" }}>
                      {l.product.publisher} · {LICENCE_TYPE[l.licence_type]}
                    </div>
                  </td>
                  <td>
                    <Usage used={l.seats_used} total={l.seats_total ?? null} />
                  </td>
                  <td className="muted">{BILLING[l.billing]}</td>
                  <td className="t-right num">
                    {l.billing === "one_time" ? (
                      <span className="muted">{money(l.cost)} once</span>
                    ) : (
                      money(l.annual_cost)
                    )}
                  </td>
                  <td>
                    <DueDate iso={l.renewal_date} />
                    {l.auto_renew ? <span className="muted" style={{ fontSize: "var(--text-sm)" }}> · auto</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table></div>
        {list.data?.length === 0 ? (
          <Empty icon={<Certificate size={28} />} title={dq ? "Nothing matches" : "No licences yet"}>
            {dq ? "Try another search." : "Add the subscriptions you pay for: Microsoft 365, Adobe, antivirus, your ERP."}
          </Empty>
        ) : null}
      </section>
      {adding ? <LicenceForm licence={null} onClose={() => setAdding(false)} /> : null}
    </div>
  );
}
