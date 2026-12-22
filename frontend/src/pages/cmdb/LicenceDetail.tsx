import { PencilSimple, Plus, X } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { del, get, post, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { useForm } from "../../app/useForm";
import { date, money } from "../../lib/format";
import { BILLING, LICENCE_TYPE } from "../../lib/labels";
import { Avatar, Badge, Button, Dialog, Empty, ErrorNote, Field, PageHead, useToast } from "../../ui";
import { ItemPicker, PersonPicker, type PersonOption } from "../../ui/pickers";
import { DueDate } from "./Items";
import { LicenceForm, Usage } from "./Licences";

type Licence = Schemas["LicenceOut"];
type Seat = Schemas["SeatOut"];

function GiveSeat({ lic, onClose }: { lic: Licence; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const f = useForm({ holder: null as PersonOption | null });
  const m = useMutation({
    mutationFn: () => post<Seat>(`/licences/${lic.id}/seats`, lic.licence_type === "per_device" ? { ci_id: f.values.holder?.id } : { user_id: f.values.holder?.id }),
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["licence", lic.id] });
      qc.invalidateQueries({ queryKey: ["seats", lic.id] });
      qc.invalidateQueries({ queryKey: ["licences"] });
      toast(`Seat given to ${s.user?.name ?? s.ci?.name}`);
      onClose();
    },
    onError: f.fail,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Give a seat"
      description={lic.seats_total != null ? `${lic.seats_total - lic.seats_used} of ${lic.seats_total} seats are free.` : "Site-wide licence: seats are tracked, not limited."}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!f.values.holder} busy={m.isPending} onClick={() => m.mutate()}>
            Give seat
          </Button>
        </>
      }
    >
      <Field label={lic.licence_type === "per_device" ? "Device" : "Person"} error={f.formError ?? undefined}>
        {(id) =>
          lic.licence_type === "per_device" ? (
            <ItemPicker id={id} kind="hardware" value={f.values.holder} onChange={(o) => f.set("holder", o)} />
          ) : (
            <PersonPicker id={id} value={f.values.holder} onChange={(o) => f.set("holder", o)} />
          )
        }
      </Field>
    </Dialog>
  );
}

export default function LicenceDetail() {
  const { id } = useParams();
  const { can } = useSession();
  const qc = useQueryClient();
  const toast = useToast();
  const [dialog, setDialog] = useState<"edit" | "seat" | "cancel" | null>(null);
  const lic = useQuery({ queryKey: ["licence", Number(id)], queryFn: () => get<Licence>(`/licences/${id}`) });
  const seats = useQuery({ queryKey: ["seats", Number(id)], queryFn: () => get<Seat[]>(`/licences/${id}/seats`) });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["licence", Number(id)] });
    qc.invalidateQueries({ queryKey: ["seats", Number(id)] });
    qc.invalidateQueries({ queryKey: ["licences"] });
  };
  const release = useMutation({ mutationFn: (s: Seat) => del(`/licences/${id}/seats/${s.id}`), onSuccess: refresh });
  const cancel = useMutation({
    mutationFn: () => post(`/licences/${id}/cancel`),
    onSuccess: () => {
      refresh();
      setDialog(null);
      toast("Licence cancelled and its seats taken back");
    },
  });
  if (lic.error) return <div className="page"><ErrorNote error={lic.error} /></div>;
  const l = lic.data;
  if (!l) return <div className="page" aria-busy />;
  const free = l.seats_total != null ? l.seats_total - l.seats_used : null;
  const perSeat = l.seats_total ? Number(l.annual_cost) / l.seats_total : null;
  return (
    <div className="page">
      <PageHead
        eyebrow={
          <>
            <Link to="/licences">Licences</Link>
            <span className="faint">/</span>
            <span>{l.product.publisher}</span>
          </>
        }
        title={
          <span className="row" style={{ gap: 12 }}>
            {l.name} {l.cancelled_at ? <Badge>Cancelled</Badge> : null}
          </span>
        }
        sub={`${l.product.name} · ${LICENCE_TYPE[l.licence_type]} · ${BILLING[l.billing]}`}
        actions={
          can("agent") && !l.cancelled_at ? (
            <>
              <Button onClick={() => setDialog("edit")}>
                <PencilSimple size={15} /> Edit
              </Button>
              <Button variant="primary" onClick={() => setDialog("seat")} disabled={free !== null && free <= 0}>
                <Plus size={15} weight="bold" /> Give a seat
              </Button>
            </>
          ) : null
        }
      />
      <div className="stats">
        <div className="stat">
          <div className="stat__label">Seats</div>
          <div style={{ marginTop: 8 }}>
            <Usage used={l.seats_used} total={l.seats_total ?? null} />
          </div>
          <div className="stat__note">{free === null ? "Site-wide" : free > 0 ? `${free} free` : free === 0 ? "None free" : `${-free} over`}</div>
        </div>
        <div className="stat">
          <div className="stat__label">Per year</div>
          <div className="stat__value num">{money(l.annual_cost)}</div>
          {perSeat ? <div className="stat__note num">{money(perSeat)} a seat</div> : null}
        </div>
        <div className="stat">
          <div className="stat__label">Renews</div>
          <div className="stat__value" style={{ fontSize: "var(--text-xl)" }}>
            <DueDate iso={l.renewal_date} />
          </div>
          <div className="stat__note">{l.auto_renew ? "Automatically" : "Needs a decision"}</div>
        </div>
        <div className="stat">
          <div className="stat__label">Owner</div>
          <div style={{ marginTop: 6 }}>
            {l.owner ? (
              <span className="row">
                <Avatar name={l.owner.name} size="sm" /> {l.owner.name}
              </span>
            ) : (
              <span className="faint">Nobody yet</span>
            )}
          </div>
          <div className="stat__note">{l.department?.name ?? "IT-wide"}</div>
        </div>
      </div>
      <section className="panel">
        <div className="panel__head">
          <h2 style={{ flex: 1 }}>Who has a seat</h2>
          <span className="muted num">{seats.data?.length ?? ""}</span>
        </div>
        {seats.data?.length === 0 ? <Empty title="No seats given out yet">{free ? `All ${free} seats are free.` : null}</Empty> : null}
        <div className="table-wrap"><table className="table">
          <tbody>
            {seats.data?.map((s) => (
              <tr key={s.id}>
                <td>
                  {s.user ? (
                    <span className="row">
                      <Avatar name={s.user.name} size="sm" />
                      {s.user.name}
                      <span className="muted">{s.user.email}</span>
                    </span>
                  ) : s.ci ? (
                    <Link className="link" to={`/items/${s.ci.id}`}>
                      {s.ci.name}
                    </Link>
                  ) : null}
                </td>
                <td className="muted">Since {date(s.assigned_at)}</td>
                <td className="t-shrink">
                  {can("agent") && !l.cancelled_at ? (
                    <Button size="sm" variant="ghost" onClick={() => release.mutate(s)}>
                      <X size={13} /> Take back
                    </Button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>
      {l.notes ? (
        <section className="panel" style={{ marginTop: 16 }}>
          <div className="panel__body" style={{ whiteSpace: "pre-wrap" }}>
            {l.notes}
          </div>
        </section>
      ) : null}
      {can("agent") && !l.cancelled_at ? (
        <div style={{ marginTop: 24 }}>
          <Button variant="danger" size="sm" onClick={() => setDialog("cancel")}>
            Cancel this licence
          </Button>
        </div>
      ) : null}
      {dialog === "edit" ? <LicenceForm licence={l} onClose={() => setDialog(null)} /> : null}
      {dialog === "seat" ? <GiveSeat lic={l} onClose={() => setDialog(null)} /> : null}
      {dialog === "cancel" ? (
        <Dialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={`Cancel ${l.name}?`}
          description="Every seat is taken back and it stops counting toward yearly cost. The history stays."
          footer={
            <>
              <Button onClick={() => setDialog(null)}>Keep it</Button>
              <Button variant="danger" busy={cancel.isPending} onClick={() => cancel.mutate()}>
                Cancel licence
              </Button>
            </>
          }
        >
          <p className="muted">{l.seats_used} seats will be taken back.</p>
        </Dialog>
      ) : null}
    </div>
  );
}
