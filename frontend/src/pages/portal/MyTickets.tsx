import { Plus, Tray } from "@phosphor-icons/react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get, type Page } from "../../api/client";
import { ago } from "../../lib/format";
import { Empty, ErrorNote, PageHead } from "../../ui";
import { TicketStatus, type TicketRow } from "../desk/parts";

export default function MyTickets() {
  const [state, setState] = useState<"open" | "closed">("open");
  const list = useQuery({
    queryKey: ["tickets", "me", state],
    queryFn: () => get<Page<TicketRow>>("/me/tickets", { state, limit: 100 }),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="page page--narrow">
      <PageHead
        title="Your requests"
        sub="Everything you've asked IT for, and where it stands."
        actions={
          <Link to="/portal" className="btn btn--primary">
            <Plus size={15} weight="bold" /> Ask for help
          </Link>
        }
      />
      <div className="segmented" style={{ marginBottom: 16 }}>
        <button className={state === "open" ? "is-on" : ""} onClick={() => setState("open")}>
          Open
        </button>
        <button className={state === "closed" ? "is-on" : ""} onClick={() => setState("closed")}>
          Closed
        </button>
      </div>
      {list.error ? <ErrorNote error={list.error} /> : null}
      {list.data && !list.data.items.length ? (
        <section className="panel">
          <Empty icon={<Tray size={22} />} title={state === "open" ? "Nothing open" : "Nothing closed yet"}>
            {state === "open" ? "When you ask IT for something, you can follow it here." : "Closed requests stay here for your records."}
          </Empty>
        </section>
      ) : (
        <ul className="my-tickets my-tickets--page">
          {list.data?.items.map((t) => (
            <li key={t.id}>
              <Link to={`/portal/tickets/${t.number}`}>
                <span className="my-tickets__title">{t.title}</span>
                <span className="my-tickets__meta">
                  <TicketStatus status={t.status} forRequester />
                  <span className="faint">
                    {t.ref} · updated {ago(t.updated_at)}
                    {t.assignee ? ` · ${t.assignee.name} is on it` : ""}
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
