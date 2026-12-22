import { Plus, Trash } from "@phosphor-icons/react";
import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { del, get, patch, post, put, type Schemas } from "../../api/client";
import { PRIORITY } from "../../lib/desk";
import { date } from "../../lib/format";
import { Button, ErrorNote, Input, PageHead, Select, useToast } from "../../ui";

type Policy = Schemas["PolicyOut"];
const DAYS: [string, string][] = [
  ["mon", "Monday"],
  ["tue", "Tuesday"],
  ["wed", "Wednesday"],
  ["thu", "Thursday"],
  ["fri", "Friday"],
  ["sat", "Saturday"],
  ["sun", "Sunday"],
];

function minutesToText(m: number) {
  if (m % 1440 === 0) return `${m / 1440}d`;
  if (m % 60 === 0) return `${m / 60}h`;
  return `${m}m`;
}
function textToMinutes(s: string): number | null {
  const t = s.trim().toLowerCase();
  const m = t.match(/^(\d+(?:\.\d+)?)\s*(m|min|h|hr|hours?|d|days?)?$/);
  if (!m) return null;
  const n = Number(m[1]);
  const unit = m[2] ?? "m";
  const mins = unit.startsWith("d") ? n * 1440 : unit.startsWith("h") ? n * 60 : n;
  return Math.round(mins);
}

function Targets() {
  const qc = useQueryClient();
  const toast = useToast();
  const pols = useQuery({ queryKey: ["sla-policies"], queryFn: () => get<Policy[]>("/sla-policies") });
  const [draft, setDraft] = useState<Record<number, { response: string; resolve: string; business: boolean }>>({});
  useEffect(() => {
    if (pols.data)
      setDraft(
        Object.fromEntries(
          pols.data.map((p) => [p.id, { response: minutesToText(p.response_minutes), resolve: minutesToText(p.resolve_minutes), business: p.calendar_id !== null }]),
        ),
      );
  }, [pols.data]);
  const save = useMutation({
    mutationFn: () =>
      put<Policy[]>(
        "/sla-policies",
        pols.data!.map((p) => ({
          id: p.id,
          response_minutes: textToMinutes(draft[p.id].response),
          resolve_minutes: textToMinutes(draft[p.id].resolve),
          business_hours: draft[p.id].business,
        })),
      ),
    onSuccess: (d) => {
      qc.setQueryData(["sla-policies"], d);
      toast("Targets saved. New tickets use them; open ones keep theirs.");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't save.", "error"),
  });
  const invalid = Object.values(draft).some((d) => textToMinutes(d.response) === null || textToMinutes(d.resolve) === null);
  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Response and resolve targets</h2>
        <div className="spacer" />
        <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
          Write 30m, 4h or 3d.
        </span>
      </div>
      {pols.error ? <ErrorNote error={pols.error} /> : null}
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Kind</th>
              <th>Priority</th>
              <th>First response</th>
              <th>Resolve</th>
              <th>Clock runs</th>
            </tr>
          </thead>
          <tbody>
            {pols.data?.map((p) => {
              const d = draft[p.id];
              if (!d) return null;
              const set = (k: "response" | "resolve" | "business", v: string | boolean) => setDraft({ ...draft, [p.id]: { ...d, [k]: v } });
              return (
                <tr key={p.id}>
                  <td>{p.ticket_type === "incident" ? "Incident" : "Request"}</td>
                  <td>
                    <span className={`pri pri--${p.priority}`}>{PRIORITY[p.priority].label}</span> <span className="muted">{PRIORITY[p.priority].long}</span>
                  </td>
                  <td style={{ width: 130 }}>
                    <Input value={d.response} onChange={(e) => set("response", e.target.value)} invalid={textToMinutes(d.response) === null} aria-label="First response target" style={{ height: 30 }} />
                  </td>
                  <td style={{ width: 130 }}>
                    <Input value={d.resolve} onChange={(e) => set("resolve", e.target.value)} invalid={textToMinutes(d.resolve) === null} aria-label="Resolve target" style={{ height: 30 }} />
                  </td>
                  <td style={{ width: 200 }}>
                    <Select value={d.business ? "b" : "a"} onChange={(e) => set("business", e.target.value === "b")} style={{ height: 30 }} aria-label="Clock">
                      <option value="b">In business hours</option>
                      <option value="a">Around the clock</option>
                    </Select>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="panel__foot row">
        <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
          The resolve clock pauses while a ticket waits on the requester.
        </span>
        <div className="spacer" />
        <Button variant="primary" onClick={() => save.mutate()} busy={save.isPending} disabled={invalid || !pols.data}>
          Save targets
        </Button>
      </div>
    </section>
  );
}

function Hours() {
  const qc = useQueryClient();
  const toast = useToast();
  const cal = useQuery({ queryKey: ["calendar"], queryFn: () => get<Schemas["CalendarOut"]>("/calendar") });
  const [hours, setHours] = useState<Record<string, string[][]>>({});
  const [hol, setHol] = useState({ day: "", name: "" });
  useEffect(() => {
    if (cal.data) setHours(cal.data.hours);
  }, [cal.data]);
  const save = useMutation({
    mutationFn: () => put<Schemas["CalendarOut"]>("/calendar", { hours }),
    onSuccess: (d) => {
      qc.setQueryData(["calendar"], d);
      toast("Business hours saved");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't save.", "error"),
  });
  const addHol = useMutation({
    mutationFn: () => post("/calendar/holidays", hol),
    onSuccess: () => {
      setHol({ day: "", name: "" });
      qc.invalidateQueries({ queryKey: ["calendar"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't add it.", "error"),
  });
  const rmHol = useMutation({
    mutationFn: (id: number) => del(`/calendar/holidays/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["calendar"] }),
  });
  return (
    <div className="grid-2" style={{ alignItems: "start" }}>
      <section className="panel">
        <div className="panel__head">
          <h2>Business hours</h2>
          <div className="spacer" />
          <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
            {cal.data?.timezone}
          </span>
        </div>
        <div className="panel__body hours">
          {DAYS.map(([k, label]) => {
            const span = hours[k]?.[0];
            return (
              <div key={k} className="hours__row">
                <label className="check" style={{ width: 130 }}>
                  <input
                    type="checkbox"
                    checked={!!span}
                    onChange={(e) => setHours({ ...hours, [k]: e.target.checked ? [["08:00", "17:00"]] : [] })}
                  />
                  {label}
                </label>
                {span ? (
                  <span className="row" style={{ gap: 6 }}>
                    <Input type="time" value={span[0]} onChange={(e) => setHours({ ...hours, [k]: [[e.target.value, span[1]]] })} style={{ width: 120, height: 30 }} aria-label={`${label} start`} />
                    <span className="faint">to</span>
                    <Input type="time" value={span[1]} onChange={(e) => setHours({ ...hours, [k]: [[span[0], e.target.value]] })} style={{ width: 120, height: 30 }} aria-label={`${label} end`} />
                  </span>
                ) : (
                  <span className="faint">Closed</span>
                )}
              </div>
            );
          })}
        </div>
        <div className="panel__foot row">
          <div className="spacer" />
          <Button variant="primary" onClick={() => save.mutate()} busy={save.isPending}>
            Save hours
          </Button>
        </div>
      </section>
      <section className="panel">
        <div className="panel__head">
          <h2>Holidays</h2>
        </div>
        <div className="panel__body">
          <form
            className="row"
            style={{ gap: 8 }}
            onSubmit={(e) => {
              e.preventDefault();
              addHol.mutate();
            }}
          >
            <Input type="date" value={hol.day} onChange={(e) => setHol({ ...hol, day: e.target.value })} style={{ width: 160 }} aria-label="Date" required />
            <Input value={hol.name} onChange={(e) => setHol({ ...hol, name: e.target.value })} placeholder="Rizal Day" aria-label="Holiday name" required />
            <Button type="submit" busy={addHol.isPending}>
              <Plus size={14} /> Add
            </Button>
          </form>
          {cal.data?.holidays.length ? (
            <ul className="mini-list" style={{ marginTop: 12 }}>
              {cal.data.holidays.map((h) => (
                <li key={h.id}>
                  <span className="num" style={{ width: 110 }}>{date(h.day)}</span>
                  <span>{h.name}</span>
                  <button className="mini-list__act" onClick={() => rmHol.mutate(h.id)} aria-label={`Remove ${h.name}`}>
                    <Trash size={13} />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted" style={{ marginTop: 12 }}>
              No holidays yet. Targets in business hours skip these days.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}

function Categories() {
  const qc = useQueryClient();
  const toast = useToast();
  const cats = useQuery({ queryKey: ["categories"], queryFn: () => get<Schemas["CategoryOut"][]>("/categories") });
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups") });
  const [name, setName] = useState("");
  const add = useMutation({
    mutationFn: () => post("/categories", { name }),
    onSuccess: () => {
      setName("");
      qc.invalidateQueries({ queryKey: ["categories"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't add it.", "error"),
  });
  const save = useMutation({
    mutationFn: (c: Schemas["CategoryOut"]) => patch(`/categories/${c.id}`, { name: c.name, default_group_id: c.default_group_id, active: c.active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["categories"] }),
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't save.", "error"),
  });
  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Categories</h2>
        <div className="spacer" />
        <form
          className="row"
          style={{ gap: 8 }}
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) add.mutate();
          }}
        >
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="New category" style={{ height: 30, width: 200 }} aria-label="New category" />
          <Button type="submit" size="sm">
            <Plus size={13} /> Add
          </Button>
        </form>
      </div>
      <div className="table-wrap"><table className="table">
        <thead>
          <tr>
            <th>Name</th>
            <th>Sends new tickets to</th>
            <th>In use</th>
          </tr>
        </thead>
        <tbody>
          {cats.data?.map((c) => (
            <tr key={c.id}>
              <td style={{ fontWeight: 500 }}>{c.name}</td>
              <td style={{ width: 260 }}>
                <Select
                  value={c.default_group_id ?? ""}
                  onChange={(e) => save.mutate({ ...c, default_group_id: e.target.value ? Number(e.target.value) : null })}
                  style={{ height: 30 }}
                  aria-label={`Group for ${c.name}`}
                >
                  <option value="">No default</option>
                  {groups.data?.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.name}
                    </option>
                  ))}
                </Select>
              </td>
              <td style={{ width: 90 }}>
                <label className="check">
                  <input type="checkbox" checked={c.active} onChange={(e) => save.mutate({ ...c, active: e.target.checked })} />
                  <span className="sr-only">Active</span>
                </label>
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </section>
  );
}

export default function DeskSettings() {
  return (
    <div className="page">
      <PageHead title="Service desk settings" sub="Targets, working hours and how tickets are sorted." />
      <Tabs.Root defaultValue="targets">
        <Tabs.List className="tabs__list">
          <Tabs.Trigger className="tabs__trigger" value="targets">
            Targets
          </Tabs.Trigger>
          <Tabs.Trigger className="tabs__trigger" value="hours">
            Hours and holidays
          </Tabs.Trigger>
          <Tabs.Trigger className="tabs__trigger" value="categories">
            Categories
          </Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="targets">
          <Targets />
        </Tabs.Content>
        <Tabs.Content value="hours">
          <Hours />
        </Tabs.Content>
        <Tabs.Content value="categories">
          <Categories />
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}
