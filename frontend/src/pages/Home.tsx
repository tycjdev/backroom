import { ArrowRight, Desktop, Lifebuoy, Storefront, UsersThree } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get, type Page, type Schemas } from "../api/client";
import { useSession } from "../app/session";
import { CHANGE_STATUS, RISK, windowText } from "../lib/itil";
import { daysUntil } from "../lib/labels";
import { Button } from "../ui";
import { useQueueCounts } from "./desk/Queue";
import { PriorityTag, Sla, type TicketRow } from "./desk/parts";
import { useMyApprovals } from "./itil/Approvals";
import Portal from "./portal/Portal";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function Step({ done, to, title, body, icon }: { done: boolean; to: string; title: string; body: string; icon: React.ReactNode }) {
  return (
    <Link to={to} className={`setup-step ${done ? "is-done" : ""}`}>
      <span className="setup-step__icon">{icon}</span>
      <span style={{ flex: 1 }}>
        <span className="setup-step__title">{title}</span>
        <span className="setup-step__body">{body}</span>
      </span>
      {done ? <span className="badge badge--green">Done</span> : <ArrowRight size={16} className="faint" />}
    </Link>
  );
}

const HIDE = "backroom:setup-done";

function AdminSetup() {
  const [hidden, setHidden] = useState(() => localStorage.getItem(HIDE) === "1");
  const on = !hidden;
  const users = useQuery({ queryKey: ["users", "count"], enabled: on, queryFn: () => get<Page<Schemas["UserOut"]>>("/users", { limit: 1 }) });
  const items = useQuery({ queryKey: ["items", "count"], enabled: on, queryFn: () => get<Page<Schemas["CIOut"]>>("/items", { limit: 1 }) });
  const tickets = useQuery({ queryKey: ["tickets", "count"], enabled: on, queryFn: () => get<Page<TicketRow>>("/tickets", { view: "all", limit: 1 }) });
  const forms = useQuery({ queryKey: ["catalogue"], enabled: on, queryFn: () => get<Schemas["CatalogueOut"][]>("/catalogue") });
  if (hidden || !users.data || !items.data || !tickets.data || !forms.data) return null;
  const steps = [
    {
      done: forms.data.length > 0,
      to: "/admin/catalogue",
      icon: <Storefront size={18} />,
      title: "Choose what people can ask for",
      body: "Request forms, such as a new laptop or access to a folder.",
    },
    {
      done: tickets.data.total > 0,
      to: "/portal/report",
      icon: <Lifebuoy size={18} />,
      title: "Report a test problem",
      body: "See what your colleagues will see, then answer it from Tickets.",
    },
    {
      done: users.data.total > 1,
      to: "/admin/people",
      icon: <UsersThree size={18} />,
      title: "Add your people",
      body: "Agents answer tickets. Employees raise them.",
    },
    {
      done: items.data.total > 0,
      to: "/devices/import",
      icon: <Desktop size={18} />,
      title: "Bring in your devices",
      body: "Import the spreadsheet you already have, or add one by hand.",
    },
  ];
  const left = steps.filter((s) => !s.done).length;
  if (!left) return null;
  return (
    <section className="panel">
      <div className="panel__head">
        <h2 style={{ flex: 1 }}>Get started</h2>
        <span className="muted num" style={{ fontSize: "var(--text-sm)" }}>
          {steps.length - left} of {steps.length} done
        </span>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            localStorage.setItem(HIDE, "1");
            setHidden(true);
          }}
        >
          Hide
        </Button>
      </div>
      <div className="setup-steps">
        {steps.map((s) => (
          <Step key={s.title} {...s} />
        ))}
      </div>
    </section>
  );
}

function Waiting() {
  const q = useMyApprovals();
  return (
    <section className="panel">
      <div className="panel__head">
        <h2 style={{ flex: 1 }}>Waiting for your approval</h2>
        <Link to="/approvals" className="panel__link">
          All approvals
        </Link>
      </div>
      {q.data?.length ? (
        <ul className="brief">
          {q.data.slice(0, 4).map(({ change: c }) => (
            <li key={c.id}>
              <Link to={`/changes/${c.number}`}>
                <span className="brief__title">{c.title}</span>
                <span className="brief__note">
                  {windowText(c.planned_start, c.planned_end)} · {RISK[c.risk].label}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="panel__body muted">{q.data ? "Nothing is waiting on you." : "Loading…"}</div>
      )}
    </section>
  );
}

function ComingUp() {
  const changes = useQuery({
    queryKey: ["changes", { home: true }],
    queryFn: () => get<Page<Schemas["ChangeRow"]>>("/changes", { state: "active", limit: 20 }),
  });
  const alerts = useQuery({ queryKey: ["alerts", "open"], queryFn: () => get<Schemas["AlertOut"][]>("/alerts", { status: "open" }) });
  const planned = (changes.data?.items ?? [])
    .filter((c) => c.planned_start && new Date(c.planned_end ?? c.planned_start).getTime() > Date.now())
    .sort((a, b) => (a.planned_start ?? "").localeCompare(b.planned_start ?? ""))
    .slice(0, 4);
  // What still lies ahead comes first; dates long gone are on the Alerts page.
  const ahead = (alerts.data ?? []).filter((a) => (daysUntil(a.due_date) ?? -1) >= 0).slice(0, 4);
  const late = (alerts.data ?? []).filter((a) => (daysUntil(a.due_date) ?? 0) < 0).length;
  return (
    <>
      <section className="panel">
        <div className="panel__head">
          <h2 style={{ flex: 1 }}>Planned changes</h2>
          <Link to="/changes" className="panel__link">
            Calendar
          </Link>
        </div>
        {planned.length ? (
          <ul className="brief">
            {planned.map((c) => (
              <li key={c.id}>
                <Link to={`/changes/${c.number}`}>
                  <span className="brief__title">{c.title}</span>
                  <span className="brief__note">
                    {windowText(c.planned_start, c.planned_end)} · {CHANGE_STATUS[c.status].label}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <div className="panel__body muted">No changes planned.</div>
        )}
      </section>
      <section className="panel">
        <div className="panel__head">
          <h2 style={{ flex: 1 }}>Warranties and renewals</h2>
          <Link to="/alerts" className="panel__link">
            All alerts
          </Link>
        </div>
        {ahead.length ? (
          <ul className="brief">
            {ahead.map((a) => (
              <li key={a.id}>
                <Link to={a.ci ? `/items/${a.ci.id}` : a.licence ? `/licences/${a.licence.id}` : "/alerts"}>
                  <span className="brief__title">{a.message}</span>
                  <span className="brief__note">{daysUntil(a.due_date) === 0 ? "today" : `in ${daysUntil(a.due_date)} days`}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <div className="panel__body muted">Nothing coming up.</div>
        )}
        {late ? (
          <Link to="/alerts" className="brief__late">
            {late} already past {late === 1 ? "its" : "their"} date
          </Link>
        ) : null}
      </section>
    </>
  );
}

function DeskSummary() {
  const { me } = useSession();
  const counts = useQueueCounts();
  // With no tickets of your own, the most urgent ones across the desk are the useful thing to see.
  const reader = !me.roles.includes("agent");
  const view = reader || counts.data?.mine === 0 ? "open" : "mine";
  const next = useQuery({
    queryKey: ["tickets", { view, home: true }],
    queryFn: () => get<Page<TicketRow>>("/tickets", { view, limit: 8 }),
  });
  const c = counts.data;
  const tiles: [string, string, number | undefined, string][] = [
    reader ? ["open", "Open now", c?.open, ""] : ["mine", "Assigned to you", c?.mine, ""],
    ["unassigned", "Nobody has it yet", c?.unassigned, ""],
    ["breaching", "Late or nearly late", c?.breaching, c?.breaching ? "is-hot" : ""],
    ["waiting", "Waiting on someone", c?.waiting, ""],
  ];
  return (
    <>
      <div className="stats stats--links">
        {tiles.map(([view, label, n, cls]) => (
          <Link key={view} to={`/desk?view=${view}`} className={`stat ${cls}`}>
            <div className="stat__label">{label}</div>
            <div className="stat__value num">{n ?? "–"}</div>
          </Link>
        ))}
      </div>
      <section className="panel">
        <div className="panel__head">
          <h2 style={{ flex: 1 }}>{view === "open" ? "Most urgent" : "Up next for you"}</h2>
          <Link to={`/desk?view=${view}`} className="panel__link">
            Open the desk
          </Link>
        </div>
        {next.data && !next.data.items.length ? (
          <div className="panel__body muted">No open tickets.</div>
        ) : (
          <ul className="up-next">
            {next.data?.items.map((t) => (
              <li key={t.id}>
                <Link to={`/desk/${t.number}`}>
                  <PriorityTag priority={t.priority} />
                  <span className="up-next__title">{t.title}</span>
                  <span className="faint up-next__who">{t.requester.name}</span>
                  <Sla t={t} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

export default function Home() {
  const { me, can } = useSession();
  if (!can("agent", "approver", "auditor")) return <Portal />;
  return (
    <div className="page">
      <header className="page-head">
        <div className="page-head__text">
          <div className="page-head__eyebrow">
            {new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}
          </div>
          <h1>
            {greeting()}, {me.name.split(" ")[0]}
          </h1>
        </div>
      </header>
      <div className="home">
        <div className="home__main">
          {can("admin") ? <AdminSetup /> : null}
          {me.roles.includes("approver") ? <Waiting /> : null}
          {can("agent", "auditor") ? <DeskSummary /> : null}
        </div>
        <aside className="home__side">
          <ComingUp />
        </aside>
      </div>
    </div>
  );
}
