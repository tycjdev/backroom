import * as Tabs from "@radix-ui/react-tabs";
import { ArrowLeft, ArrowRight, LinkSimple, PencilSimple, SignIn, SignOut, Trash } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { del, get, post, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { useForm } from "../../app/useForm";
import { ago, date, dateTime, money } from "../../lib/format";
import { CRITICALITY, HARDWARE, REL_LABEL, TYPE_LABEL } from "../../lib/labels";
import { Avatar, Badge, Button, Dialog, Empty, ErrorNote, Field, Input, Select, Textarea, Tip, useToast } from "../../ui";
import { ItemPicker, PersonPicker, type PersonOption } from "../../ui/pickers";
import { ChangeList } from "../admin/Audit";
import { AgentFacts, SoftwareTab } from "./Facts";
import { ImpactPanel } from "./Impact";
import { ItemForm } from "./ItemForm";
import { DueDate, StatusBadge } from "./Items";

type CI = Schemas["CIOut"];
type Assignment = Schemas["AssignmentOut"];
type Rel = Schemas["RelationshipOut"];

function CheckoutDialog({ ci, onClose }: { ci: CI; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const locations = useQuery({ queryKey: ["locations"], queryFn: () => get<Schemas["LocationOut"][]>("/locations") });
  const f = useForm({ to: "person", person: null as PersonOption | null, location_id: "", expected_return: "", note: "" });
  const m = useMutation({
    mutationFn: () =>
      post<Assignment>(`/items/${ci.id}/checkout`, {
        user_id: f.values.to === "person" ? f.values.person?.id ?? null : null,
        location_id: f.values.to === "location" && f.values.location_id ? Number(f.values.location_id) : null,
        expected_return: f.values.expected_return || null,
        note: f.values.note || null,
      }),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ["item", ci.id] });
      qc.invalidateQueries({ queryKey: ["items"] });
      toast(`Checked out to ${a.user?.name ?? a.location?.name}`);
      onClose();
    },
    onError: f.fail,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Check out ${ci.name}`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={m.isPending} onClick={() => m.mutate()}>
            Check out
          </Button>
        </>
      }
    >
      <div className="segmented">
        {["person", "location"].map((t) => (
          <button key={t} className={f.values.to === t ? "is-on" : ""} onClick={() => f.set("to", t)}>
            {t === "person" ? "To a person" : "To a location"}
          </button>
        ))}
      </div>
      {f.values.to === "person" ? (
        <Field label="Person" error={f.errors.user_id || f.errors[""]}>
          {(id) => <PersonPicker id={id} value={f.values.person} onChange={(o) => f.set("person", o)} />}
        </Field>
      ) : (
        <Field label="Location" error={f.errors.location_id || f.errors[""]}>
          {(id) => (
            <Select id={id} value={f.values.location_id} onChange={(e) => f.set("location_id", e.target.value)}>
              <option value="">Choose a location</option>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <Field label="Expected back" hint="Optional, for loaners." error={f.errors.expected_return}>
        {(id) => <Input id={id} type="date" value={f.values.expected_return} onChange={(e) => f.set("expected_return", e.target.value)} />}
      </Field>
      <Field label="Note" error={f.errors.note}>
        {(id) => <Textarea id={id} rows={2} value={f.values.note} onChange={(e) => f.set("note", e.target.value)} placeholder="Charger and sleeve included" />}
      </Field>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

function CheckinDialog({ ci, holder, onClose }: { ci: CI; holder: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const f = useForm({ status: "in_stock", note: "" });
  const m = useMutation({
    mutationFn: () => post(`/items/${ci.id}/checkin`, { status: f.values.status, note: f.values.note || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["item", ci.id] });
      qc.invalidateQueries({ queryKey: ["items"] });
      toast(`${ci.name} is back`);
      onClose();
    },
    onError: f.fail,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Check in ${ci.name}`}
      description={`Returned by ${holder}.`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={m.isPending} onClick={() => m.mutate()}>
            Check in
          </Button>
        </>
      }
    >
      <Field label="Where it goes now">
        {(id) => (
          <Select id={id} value={f.values.status} onChange={(e) => f.set("status", e.target.value)}>
            <option value="in_stock">Back in stock</option>
            <option value="in_repair">Needs repair</option>
            <option value="retired">Retire it</option>
          </Select>
        )}
      </Field>
      <Field label="Condition note" error={f.errors.note}>
        {(id) => <Textarea id={id} rows={2} value={f.values.note} onChange={(e) => f.set("note", e.target.value)} placeholder="Scratched lid, battery fine" />}
      </Field>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

function LinkDialog({ ci, onClose }: { ci: CI; onClose: () => void }) {
  const qc = useQueryClient();
  const f = useForm({ kind: "depends_on", target: null as PersonOption | null });
  const m = useMutation({
    mutationFn: () => post(`/items/${ci.id}/relationships`, { kind: f.values.kind, target_id: f.values.target?.id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["rels", ci.id] });
      onClose();
    },
    onError: f.fail,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add a link"
      description="Links feed the impact view: when something fails, Backroom follows them to show what else is affected."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={m.isPending} disabled={!f.values.target} onClick={() => m.mutate()}>
            Add link
          </Button>
        </>
      }
    >
      <div className="link-sentence">
        <strong>{ci.name}</strong>
        <Select value={f.values.kind} onChange={(e) => f.set("kind", e.target.value)} style={{ width: 160 }} aria-label="Link type">
          {Object.entries(REL_LABEL).map(([k, l]) => (
            <option key={k} value={k}>
              {l.out.toLowerCase()}
            </option>
          ))}
        </Select>
      </div>
      <Field label="Item" error={f.errors.target_id}>
        {(id) => <ItemPicker id={id} value={f.values.target} onChange={(o) => f.set("target", o)} excludeId={ci.id} />}
      </Field>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

function Relationships({ ci }: { ci: CI }) {
  const { can } = useSession();
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const rels = useQuery({ queryKey: ["rels", ci.id], queryFn: () => get<Rel[]>(`/items/${ci.id}/relationships`) });
  const remove = useMutation({
    mutationFn: (id: number) => del(`/relationships/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rels", ci.id] }),
  });
  const groups = new Map<string, Rel[]>();
  for (const r of rels.data ?? []) {
    const label = REL_LABEL[r.kind][r.direction as "in" | "out"];
    groups.set(label, [...(groups.get(label) ?? []), r]);
  }
  return (
    <section className="panel">
      <div className="panel__head">
        <h2 style={{ flex: 1 }}>Links</h2>
        {can("agent") ? (
          <Button size="sm" onClick={() => setAdding(true)}>
            <LinkSimple size={14} /> Add link
          </Button>
        ) : null}
      </div>
      {rels.data?.length === 0 ? (
        <Empty title="Not linked to anything">Link this item to what it runs on and what depends on it.</Empty>
      ) : (
        <div className="rel-groups">
          {[...groups.entries()].map(([label, rs]) => (
            <div key={label} className="rel-group">
              <div className="rel-group__label">{label}</div>
              {rs.map((r) => (
                <div key={r.id} className="rel">
                  {r.direction === "out" ? <ArrowRight size={14} className="faint" /> : <ArrowLeft size={14} className="faint" />}
                  <Link to={`/items/${r.other.id}`} className="rel__name">
                    {r.other.name}
                  </Link>
                  <span className="muted">{TYPE_LABEL[r.other.ci_type]}</span>
                  {r.other.tag ? <span className="tag">{r.other.tag}</span> : null}
                  <div className="spacer" />
                  {can("agent") ? (
                    <Tip label="Remove link">
                      <Button size="sm" variant="ghost" icon aria-label="Remove link" onClick={() => remove.mutate(r.id)}>
                        <Trash size={14} />
                      </Button>
                    </Tip>
                  ) : null}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
      {adding ? <LinkDialog ci={ci} onClose={() => setAdding(false)} /> : null}
    </section>
  );
}

function History({ ci }: { ci: CI }) {
  const assignments = useQuery({ queryKey: ["assignments", ci.id], queryFn: () => get<Assignment[]>(`/items/${ci.id}/assignments`), enabled: HARDWARE.includes(ci.ci_type) });
  const audit = useQuery({ queryKey: ["audit", "ci", ci.id], queryFn: () => get<Page<Schemas["AuditOut"]>>("/audit", { entity: "ci", entity_id: String(ci.id), limit: 100 }) });
  return (
    <div className="stack">
      {HARDWARE.includes(ci.ci_type) ? (
        <section className="panel">
          <div className="panel__head">
            <h2>Who had it</h2>
          </div>
          {assignments.data?.length === 0 ? <Empty title="Never checked out" /> : null}
          <div className="table-wrap"><table className="table">
            <tbody>
              {assignments.data?.map((a) => (
                <tr key={a.id}>
                  <td>
                    <span className="row">
                      {a.user ? <Avatar name={a.user.name} size="sm" /> : null}
                      {a.user?.name ?? a.location?.name}
                    </span>
                  </td>
                  <td className="muted num">
                    {date(a.checked_out_at)} → {a.returned_at ? date(a.returned_at) : <Badge tone="green">Has it now</Badge>}
                  </td>
                  <td className="muted">{a.acknowledged_at ? `Confirmed ${ago(a.acknowledged_at)}` : a.user && !a.returned_at ? "Not confirmed yet" : ""}</td>
                  <td className="muted">{a.return_note || a.note}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>
      ) : null}
      <section className="panel">
        <div className="panel__head">
          <h2>Change history</h2>
        </div>
        <ol className="timeline">
          {audit.data?.items.map((e) => (
            <li key={e.id}>
              <div className="timeline__meta">
                {e.actor?.name ?? e.actor_type} · <Tip label={dateTime(e.at)}><span>{ago(e.at)}</span></Tip>
              </div>
              <div>{e.summary}</div>
              <ChangeList entry={e} />
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

function Seats({ ci }: { ci: CI }) {
  const seats = useQuery({ queryKey: ["item-seats", ci.id], queryFn: () => get<{ seat_id: number; licence_id: number; licence: string; assigned_at: string }[]>(`/items/${ci.id}/seats`) });
  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Licences on this device</h2>
      </div>
      {seats.data?.length === 0 ? <Empty title="No device licences">Per-device licence seats given to this device appear here.</Empty> : null}
      <div className="table-wrap"><table className="table">
        <tbody>
          {seats.data?.map((s) => (
            <tr key={s.seat_id}>
              <td>
                <Link className="link" to={`/licences/${s.licence_id}`}>
                  {s.licence}
                </Link>
              </td>
              <td className="muted">Since {date(s.assigned_at)}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </section>
  );
}

export default function ItemDetail() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "overview";
  const { can } = useSession();
  const [dialog, setDialog] = useState<"edit" | "out" | "in" | null>(null);
  const q = useQuery({ queryKey: ["item", Number(id)], queryFn: () => get<CI>(`/items/${id}`) });
  const current = useQuery({
    queryKey: ["assignments", Number(id)],
    queryFn: () => get<Assignment[]>(`/items/${id}/assignments`),
    enabled: !!q.data && HARDWARE.includes(q.data.ci_type) && can("agent", "approver", "auditor"),
  });
  if (q.error) return <div className="page"><ErrorNote error={q.error} /></div>;
  const ci = q.data;
  if (!ci) return <div className="page" aria-busy />;
  const hw = HARDWARE.includes(ci.ci_type);
  const open = current.data?.find((a) => !a.returned_at);
  const holder = open?.user?.name ?? open?.location?.name ?? "";
  return (
    <div className="page">
      <header className="page-head">
        <div className="page-head__text">
          <div className="page-head__eyebrow">
            <Link to={hw ? "/devices" : "/services"}>{hw ? "Devices" : "Services"}</Link>
            <span className="faint">/</span>
            <span>{TYPE_LABEL[ci.ci_type]}</span>
          </div>
          <div className="row" style={{ gap: 12 }}>
            <h1>{ci.name}</h1>
            <StatusBadge status={ci.status} />
            {ci.criticality ? <Badge tone={CRITICALITY[ci.criticality].tone}>{ci.criticality === "critical" ? "Critical to the business" : `${CRITICALITY[ci.criticality].label} importance`}</Badge> : null}
          </div>
          <div className="row muted" style={{ marginTop: 6, gap: 12 }}>
            {ci.tag ? <span className="tag">{ci.tag}</span> : null}
            {ci.serial ? <span className="mono">SN {ci.serial}</span> : null}
            {ci.hostname ? <span className="mono">{ci.hostname}</span> : null}
          </div>
        </div>
        {can("agent") ? (
          <div className="row">
            {hw && !["retired", "disposed"].includes(ci.status) ? (
              open ? (
                <Button onClick={() => setDialog("in")}>
                  <SignIn size={15} /> Check in
                </Button>
              ) : (
                <Button variant="primary" onClick={() => setDialog("out")}>
                  <SignOut size={15} /> Check out
                </Button>
              )
            ) : null}
            <Button onClick={() => setDialog("edit")}>
              <PencilSimple size={15} /> Edit
            </Button>
          </div>
        ) : null}
      </header>

      <div className={`detail ${tab === "impact" ? "detail--full" : ""}`}>
        <div className="detail__main">
          <Tabs.Root value={tab} onValueChange={(v) => setParams(v === "overview" ? {} : { tab: v }, { replace: true })}>
            <Tabs.List className="tabs__list">
              <Tabs.Trigger className="tabs__trigger" value="overview">
                Overview
              </Tabs.Trigger>
              <Tabs.Trigger className="tabs__trigger" value="links">
                Links
              </Tabs.Trigger>
              <Tabs.Trigger className="tabs__trigger" value="impact">
                Impact
              </Tabs.Trigger>
              {hw && ci.last_seen_at ? (
                <Tabs.Trigger className="tabs__trigger" value="software">
                  Software
                </Tabs.Trigger>
              ) : null}
              {hw ? (
                <Tabs.Trigger className="tabs__trigger" value="licences">
                  Licences
                </Tabs.Trigger>
              ) : null}
              <Tabs.Trigger className="tabs__trigger" value="history">
                History
              </Tabs.Trigger>
            </Tabs.List>
            <Tabs.Content value="overview">
              <section className="panel">
                <div className="panel__body">
                  <dl className="dl">
                    {hw ? (
                      <>
                        <dt>Model</dt>
                        <dd>{ci.model ? `${ci.model.manufacturer} ${ci.model.name}` : <span className="faint">—</span>}</dd>
                      </>
                    ) : null}
                    <dt>Location</dt>
                    <dd>{ci.location?.name ?? <span className="faint">—</span>}</dd>
                    <dt>Department</dt>
                    <dd>{ci.department?.name ?? <span className="faint">—</span>}</dd>
                    <dt>Vendor</dt>
                    <dd>{ci.vendor?.name ?? <span className="faint">—</span>}</dd>
                    {hw ? (
                      <>
                        <dt>Bought</dt>
                        <dd className="num">
                          {ci.purchase_date ? date(ci.purchase_date) : "—"}
                          {ci.purchase_cost ? <span className="muted"> · {money(ci.purchase_cost)}</span> : null}
                        </dd>
                        <dt>Warranty ends</dt>
                        <dd>
                          <DueDate iso={ci.warranty_end} />
                        </dd>
                        <dt>Refresh due</dt>
                        <dd>
                          <DueDate iso={ci.refresh_due} />
                        </dd>
                      </>
                    ) : null}
                    {Object.keys(ci.attributes ?? {}).length ? (
                      <>
                        <dt>Reported specs</dt>
                        <dd className="mono" style={{ fontSize: "var(--text-sm)" }}>
                          {Object.entries(ci.attributes).map(([k, v]) => (
                            <div key={k}>
                              {k}: {String(v)}
                            </div>
                          ))}
                        </dd>
                      </>
                    ) : null}
                    {ci.description ? (
                      <>
                        <dt>Notes</dt>
                        <dd style={{ whiteSpace: "pre-wrap" }}>{ci.description}</dd>
                      </>
                    ) : null}
                  </dl>
                </div>
              </section>
              {hw ? null : <Relationships ci={ci} />}
              {hw ? <AgentFacts facts={ci.facts as never} lastSeen={ci.last_seen_at} /> : null}
            </Tabs.Content>
            <Tabs.Content value="links">
              <Relationships ci={ci} />
            </Tabs.Content>
            {hw ? (
              <Tabs.Content value="licences">
                <Seats ci={ci} />
              </Tabs.Content>
            ) : null}
            <Tabs.Content value="history">
              <History ci={ci} />
            </Tabs.Content>
            <Tabs.Content value="software">
              <SoftwareTab itemId={Number(id)} />
            </Tabs.Content>
            <Tabs.Content value="impact">
              <ImpactPanel key={id} itemId={Number(id)} />
            </Tabs.Content>
          </Tabs.Root>
        </div>
        <aside className="detail__side">
          <section className="panel side-card">
            <div className="side-card__label">{hw ? "With" : "Owner"}</div>
            {ci.owner ? (
              <div className="row" style={{ gap: 10 }}>
                <Avatar name={ci.owner.name} />
                <div>
                  <div style={{ fontWeight: 500 }}>{ci.owner.name}</div>
                  <div className="muted" style={{ fontSize: "var(--text-sm)" }}>
                    {open ? `Since ${date(open.checked_out_at)}` : ci.owner.email}
                  </div>
                </div>
              </div>
            ) : open?.location ? (
              <div>
                {open.location.name}
                <div className="muted" style={{ fontSize: "var(--text-sm)" }}>Since {date(open.checked_out_at)}</div>
              </div>
            ) : (
              <div className="muted">{!hw ? "No owner set" : ci.status === "in_stock" ? "Nobody. It's in stock." : ci.location ? `Shared, at ${ci.location.name}` : "Nobody"}</div>
            )}
            {open && open.user && !open.acknowledged_at ? <div className="side-card__note">Waiting for them to confirm they have it.</div> : null}
          </section>
          {ci.location ? (
            <section className="panel side-card">
              <div className="side-card__label">Location</div>
              <div>{ci.location.name}</div>
            </section>
          ) : null}
          <section className="panel side-card">
            <div className="side-card__label">Record</div>
            <div className="muted" style={{ fontSize: "var(--text-sm)" }}>
              Added {date(ci.created_at)}
              <br />
              Changed {ago(ci.updated_at)}
            </div>
          </section>
        </aside>
      </div>
      {dialog === "edit" ? <ItemForm item={ci} kind={hw ? "hardware" : "service"} onClose={() => setDialog(null)} /> : null}
      {dialog === "out" ? <CheckoutDialog ci={ci} onClose={() => setDialog(null)} /> : null}
      {dialog === "in" ? <CheckinDialog ci={ci} holder={holder} onClose={() => setDialog(null)} /> : null}
    </div>
  );
}

