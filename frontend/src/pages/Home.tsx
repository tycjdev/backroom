import { ArrowRight, Buildings, Key, UserCircle, UsersThree } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { get, type Page, type Schemas } from "../api/client";
import { useSession } from "../app/session";
import { useQueueCounts } from "./desk/Queue";
import { PriorityTag, Sla, type TicketRow } from "./desk/parts";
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

function AdminSetup() {
  const users = useQuery({ queryKey: ["users", "count"], queryFn: () => get<Page<Schemas["UserOut"]>>("/users", { limit: 1 }) });
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Schemas["GroupOut"][]>("/groups") });
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => get<Schemas["DepartmentOut"][]>("/departments") });
  return (
    <section className="panel">
      <div className="panel__head">
        <h2>Get your team in</h2>
      </div>
      <div className="setup-steps">
        <Step
          done={(depts.data?.length ?? 0) > 0}
          to="/admin/departments"
          icon={<Buildings size={18} />}
          title="Add departments"
          body="So spend and devices roll up to cost centres."
        />
        <Step
          done={(users.data?.total ?? 0) > 1}
          to="/admin/people"
          icon={<UsersThree size={18} />}
          title="Add people"
          body="Agents work the desk; employees raise requests."
        />
        <Step
          done={(groups.data?.length ?? 0) > 0}
          to="/admin/groups"
          icon={<UserCircle size={18} />}
          title="Create assignment groups"
          body="Service Desk first, then network, servers and end-user computing."
        />
        <Step done={false} to="/admin/api-keys" icon={<Key size={18} />} title="Connect a script" body="Optional. Use the API with a personal key." />
      </div>
    </section>
  );
}

function DeskSummary() {
  const counts = useQueueCounts();
  const next = useQuery({
    queryKey: ["tickets", { view: "mine", home: true }],
    queryFn: () => get<Page<TicketRow>>("/tickets", { view: "mine", limit: 5 }),
  });
  const c = counts.data;
  const tiles: [string, string, number | undefined, string][] = [
    ["mine", "Assigned to you", c?.mine, ""],
    ["unassigned", "Unassigned in your groups", c?.unassigned, ""],
    ["breaching", "At risk", c?.breaching, c?.breaching ? "is-hot" : ""],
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
          <h2>Up next for you</h2>
          <div className="spacer" />
          <Link to="/desk" className="muted" style={{ fontSize: "var(--text-sm)" }}>
            Open the desk
          </Link>
        </div>
        {next.data && !next.data.items.length ? (
          <div className="panel__body muted">Nothing assigned to you. Check Unassigned for something to pick up.</div>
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
    <div className="page page--narrow">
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
      <div className="stack" style={{ gap: 20 }}>
        {can("agent", "auditor") ? <DeskSummary /> : null}
        {can("admin") ? <AdminSetup /> : null}
      </div>
    </div>
  );
}
