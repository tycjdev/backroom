import { CalendarBlank, CaretLeft, CaretRight, Lightning, ListBullets, MagnifyingGlass, Plus, Snowflake, Trash } from "@phosphor-icons/react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { del, get, post, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { ago } from "../../lib/format";
import { CHANGE_STATUS, CHANGE_TYPE, fromLocalInput, RISK, windowText } from "../../lib/itil";
import { Avatar, Badge, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, SkeletonRows, Tip, useToast } from "../../ui";
import { useDebounced } from "../../ui/pickers";

type Row = Schemas["ChangeRow"];
type Freeze = Schemas["FreezeOut"];

function startOfMonth(d: Date) {
  return new Date(d.getFullYear(), d.getMonth(), 1);
}
function addDays(d: Date, n: number) {
  const x = new Date(d);
  x.setDate(x.getDate() + n);
  return x;
}
function sameDay(a: Date, b: Date) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

function FreezeDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [v, setV] = useState({ name: "", start: "", end: "", note: "" });
  const [err, setErr] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => post("/freezes", { name: v.name, starts_at: fromLocalInput(v.start), ends_at: fromLocalInput(v.end), note: v.note || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["freezes"] });
      onOpenChange(false);
    },
    onError: (e) => setErr(e instanceof Error ? e.message : "Couldn't add it."),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add a change freeze"
      description="Changes planned inside a freeze show a warning, so people move them before asking for approval."
      footer={
        <>
          {err ? <span className="field__error" style={{ marginRight: "auto" }}>{err}</span> : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} busy={m.isPending} disabled={!v.name || !v.start || !v.end}>
            Add freeze
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <div className="span-2">
          <Field label="Name">{(id) => <Input id={id} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="Year-end close" />}</Field>
        </div>
        <Field label="Starts">{(id) => <Input id={id} type="datetime-local" value={v.start} onChange={(e) => setV({ ...v, start: e.target.value })} />}</Field>
        <Field label="Ends">{(id) => <Input id={id} type="datetime-local" value={v.end} onChange={(e) => setV({ ...v, end: e.target.value })} />}</Field>
        <div className="span-2">
          <Field label="Note" hint="Optional. Shown with the warning.">{(id) => <Input id={id} value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} placeholder="Finance closes the books." />}</Field>
        </div>
      </div>
    </Dialog>
  );
}

function Calendar() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const { can } = useSession();
  const [month, setMonth] = useState(() => startOfMonth(new Date()));
  const [freezing, setFreezing] = useState(false);
  const gridStart = addDays(month, -((month.getDay() + 6) % 7)); // weeks start Monday
  const gridEnd = addDays(gridStart, 42);
  const range = { start: gridStart.toISOString(), end: gridEnd.toISOString() };
  const changes = useQuery({
    queryKey: ["changes", "calendar", range],
    queryFn: () => get<Page<Row>>("/changes", { state: "scheduled", ...range }),
    placeholderData: keepPreviousData,
  });
  const freezes = useQuery({ queryKey: ["freezes", range], queryFn: () => get<Freeze[]>("/freezes", range), placeholderData: keepPreviousData });
  const rmFreeze = useMutation({
    mutationFn: (id: number) => del(`/freezes/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["freezes"] }),
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't remove it.", "error"),
  });
  const days = useMemo(() => Array.from({ length: 42 }, (_, i) => addDays(gridStart, i)), [gridStart.getTime()]);
  const today = new Date();
  const onDay = (d: Date) => {
    const s = d.getTime();
    const e = addDays(d, 1).getTime();
    return (changes.data?.items ?? []).filter((c) => c.planned_start && c.planned_end && new Date(c.planned_start).getTime() < e && new Date(c.planned_end).getTime() > s);
  };
  const frozen = (d: Date) => {
    const s = d.getTime();
    const e = addDays(d, 1).getTime();
    return (freezes.data ?? []).filter((f) => new Date(f.starts_at).getTime() < e && new Date(f.ends_at).getTime() > s);
  };
  return (
    <div className="cal-wrap">
      <section className="panel cal">
        <div className="panel__head">
          <Button variant="ghost" size="sm" icon aria-label="Previous month" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}>
            <CaretLeft size={14} />
          </Button>
          <h2 style={{ minWidth: 150, textAlign: "center" }}>{month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</h2>
          <Button variant="ghost" size="sm" icon aria-label="Next month" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}>
            <CaretRight size={14} />
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setMonth(startOfMonth(new Date()))}>
            Today
          </Button>
          <div className="spacer" />
          <span className="cal__key">
            <span className="cal__swatch cal__swatch--freeze" /> Freeze
          </span>
        </div>
        <div className="cal__dow">
          {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => (
            <span key={d}>{d}</span>
          ))}
        </div>
        <div className="cal__grid">
          {days.map((d) => {
            const items = onDay(d);
            const fz = frozen(d);
            const out = d.getMonth() !== month.getMonth();
            return (
              <div key={d.toISOString()} className={`cal__day ${out ? "is-out" : ""} ${fz.length ? "is-frozen" : ""} ${sameDay(d, today) ? "is-today" : ""}`}>
                <div className="cal__date">
                  <span>{d.getDate()}</span>
                  {fz.length ? (
                    <Tip label={fz.map((f) => f.name).join(", ")}>
                      <Snowflake size={12} className="cal__flake" />
                    </Tip>
                  ) : null}
                </div>
                {items.slice(0, 3).map((c) => (
                  <Tip key={c.id} label={`${c.ref} · ${windowText(c.planned_start, c.planned_end)} · ${CHANGE_STATUS[c.status].label}`}>
                    <button className={`cal__chg cal__chg--${c.status}`} onClick={() => nav(`/changes/${c.number}`)}>
                      {c.change_type === "emergency" ? <Lightning size={10} weight="fill" /> : null}
                      <span className="cal__time">{new Date(c.planned_start!).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</span>
                      <span className="truncate">{c.title}</span>
                    </button>
                  </Tip>
                ))}
                {items.length > 3 ? <span className="cal__more">{items.length - 3} more</span> : null}
              </div>
            );
          })}
        </div>
      </section>
      <aside className="stack" style={{ gap: 12 }}>
        <section className="panel side-card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
            <div className="side-card__label" style={{ margin: 0 }}>
              Freezes
            </div>
            {can("admin") ? (
              <Button size="sm" variant="ghost" onClick={() => setFreezing(true)}>
                <Plus size={13} /> Add
              </Button>
            ) : null}
          </div>
          {freezes.data?.length ? (
            <ul className="mini-list" style={{ marginTop: 0 }}>
              {freezes.data.map((f) => (
                <li key={f.id} style={{ alignItems: "flex-start", paddingTop: 8, paddingBottom: 8 }}>
                  <Snowflake size={14} className="faint" style={{ marginTop: 2, flex: "none" }} />
                  <span style={{ flex: 1, minWidth: 0 }}>
                    <span style={{ display: "block", fontWeight: 500 }}>{f.name}</span>
                    <span className="faint">{windowText(f.starts_at, f.ends_at)}</span>
                  </span>
                  {can("admin") ? (
                    <button className="mini-list__act" aria-label={`Remove ${f.name}`} onClick={() => rmFreeze.mutate(f.id)}>
                      <Trash size={13} />
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted" style={{ fontSize: "var(--text-sm)" }}>
              None this month.
            </p>
          )}
        </section>
        <section className="panel side-card">
          <div className="side-card__label">Key</div>
          <div className="cal-key">
            {["awaiting_approval", "approved", "in_progress", "completed", "failed"].map((s) => (
              <span key={s} className={`cal__chg cal__chg--${s}`} style={{ cursor: "default" }}>
                {CHANGE_STATUS[s].label}
              </span>
            ))}
          </div>
        </section>
      </aside>
      <FreezeDialog open={freezing} onOpenChange={setFreezing} />
    </div>
  );
}

function List() {
  const nav = useNavigate();
  const [state, setState] = useState("active");
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 250);
  const list = useQuery({
    queryKey: ["changes", state, dq],
    queryFn: () => get<Page<Row>>("/changes", { state, q: dq, limit: 100 }),
    placeholderData: keepPreviousData,
  });
  return (
    <section className="panel">
      <div className="toolbar">
        <div className="segmented">
          {[
            ["active", "Active"],
            ["awaiting_approval", "Awaiting approval"],
            ["done", "Done"],
          ].map(([k, label]) => (
            <button key={k} className={state === k ? "is-on" : ""} onClick={() => setState(k)}>
              {label}
            </button>
          ))}
        </div>
        <div className="search" style={{ marginLeft: 8 }}>
          <MagnifyingGlass size={15} />
          <Input placeholder="Search changes" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search changes" />
        </div>
      </div>
      {list.error ? <ErrorNote error={list.error} /> : null}
      {list.data && !list.data.items.length ? (
        <Empty icon={<CalendarBlank size={22} />} title="No changes here">
          Plan one when you need to touch something people rely on.
        </Empty>
      ) : (
        <div className="table-wrap"><table className="table table--tickets">
          <thead>
            <tr>
              <th>Change</th>
              <th>When</th>
              <th>Status</th>
              <th>Owner</th>
              <th style={{ textAlign: "right" }}>Updated</th>
            </tr>
          </thead>
          {list.isLoading ? (
            <SkeletonRows cols={5} />
          ) : (
            <tbody>
              {list.data?.items.map((c) => (
                <tr key={c.id} className="is-link" onClick={() => nav(`/changes/${c.number}`)}>
                  <td style={{ maxWidth: 0, width: "42%" }}>
                    <div className="ticket-cell">
                      <Link to={`/changes/${c.number}`} className="ticket-cell__title" onClick={(e) => e.stopPropagation()}>
                        {c.change_type === "emergency" ? <Lightning size={12} weight="fill" style={{ color: "var(--red)", marginRight: 4 }} /> : null}
                        {c.title}
                      </Link>
                      <div className="ticket-cell__meta">
                        <span className="mono">{c.ref}</span>
                        <span>{CHANGE_TYPE[c.change_type].label}</span>
                        <span style={{ color: c.risk === "high" ? "var(--red)" : undefined }}>{RISK[c.risk].label}</span>
                      </div>
                    </div>
                  </td>
                  <td className="muted" style={{ whiteSpace: "nowrap" }}>
                    {windowText(c.planned_start, c.planned_end)}
                  </td>
                  <td>
                    <Badge tone={CHANGE_STATUS[c.status].tone} dot>
                      {CHANGE_STATUS[c.status].label}
                    </Badge>
                  </td>
                  <td>
                    {c.assignee ? (
                      <span className="row" style={{ gap: 6 }}>
                        <Avatar name={c.assignee.name} size="sm" />
                        {c.assignee.name.split(" ")[0]}
                      </span>
                    ) : (
                      <span className="faint">Nobody yet</span>
                    )}
                  </td>
                  <td className="muted num" style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    {ago(c.updated_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table></div>
      )}
    </section>
  );
}

export default function Changes() {
  const { can } = useSession();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "list" ? "list" : "calendar";
  return (
    <div className="page page--wide">
      <PageHead
        title="Changes"
        sub="Planned work on things people rely on, who approved it, and when it happens."
        actions={
          <>
            <div className="segmented" role="tablist">
              <button className={view === "calendar" ? "is-on" : ""} onClick={() => setParams({}, { replace: true })}>
                <CalendarBlank size={14} style={{ verticalAlign: -2, marginRight: 4 }} /> Calendar
              </button>
              <button className={view === "list" ? "is-on" : ""} onClick={() => setParams({ view: "list" }, { replace: true })}>
                <ListBullets size={14} style={{ verticalAlign: -2, marginRight: 4 }} /> List
              </button>
            </div>
            {can("agent") ? (
              <Link to="/changes/new" className="btn btn--primary">
                <Plus size={15} weight="bold" /> Plan a change
              </Link>
            ) : null}
          </>
        }
      />
      {view === "calendar" ? <Calendar /> : <List />}
    </div>
  );
}
