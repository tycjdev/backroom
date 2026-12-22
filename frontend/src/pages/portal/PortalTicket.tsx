import { ArrowLeft, CheckCircle } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import { get, type Schemas } from "../../api/client";
import { RESOLUTION } from "../../lib/desk";
import { dateTime } from "../../lib/format";
import { ErrorNote } from "../../ui";
import { Composer, Thread, TicketStatus, type Ticket, type TicketEvent } from "../desk/parts";

function plainStatus(t: Ticket): string {
  const owner = t.assignee?.name.split(" ")[0];
  switch (t.status) {
    case "new":
      return "IT has it and will pick it up soon.";
    case "open":
      return owner ? `${owner} is working on it.` : "IT is working on it.";
    case "waiting_on_requester":
      return `${owner ?? "IT"} needs something from you. Reply below.`;
    case "waiting_on_vendor":
      return "IT is waiting on a supplier. You'll hear when it moves.";
    case "resolved":
      return "IT thinks this is sorted. If it isn't, reply and it reopens.";
    default:
      return "This is closed.";
  }
}

export default function PortalTicket() {
  const { number: raw } = useParams();
  const [params] = useSearchParams();
  const number = Number(raw);
  const ticket = useQuery({ queryKey: ["ticket", number], queryFn: () => get<Ticket>(`/tickets/${number}`) });
  const events = useQuery({ queryKey: ["events", number], queryFn: () => get<TicketEvent[]>(`/tickets/${number}/events`), refetchInterval: 30_000 });
  const articles = useQuery({ queryKey: ["ticket-articles", number], queryFn: () => get<Schemas["Ref"][]>(`/tickets/${number}/articles`) });
  const t = ticket.data;
  if (ticket.error) return <div className="page"><ErrorNote error={ticket.error} /></div>;
  if (!t) return <div className="page" />;
  return (
    <div className="page portal-form">
      <Link to="/portal/tickets" className="crumbs__back">
        <ArrowLeft size={14} /> Your requests
      </Link>
      {params.get("new") ? (
        <div className="sent-note" role="status">
          <CheckCircle size={18} weight="fill" />
          <span>
            Sent. Your number is <b className="mono">{t.ref}</b>. We've emailed you a copy.
          </span>
        </div>
      ) : null}
      <header className="ticket-head" style={{ marginTop: 8 }}>
        <div style={{ minWidth: 0 }}>
          <div className="ticket-head__meta">
            <span className="mono">{t.ref}</span>
            <TicketStatus status={t.status} forRequester />
          </div>
          <h1 className="ticket-head__title">{t.title}</h1>
          <p className="muted" style={{ marginTop: 6 }}>{plainStatus(t)}</p>
        </div>
      </header>
      <div className="portal-ticket">
        <div>
          <Thread ticket={t} events={events.data ?? []} requesterView />
          <Composer ticket={t} />
        </div>
        <aside className="stack" style={{ gap: 12 }}>
          <dl className="facts">
            <dt>Raised</dt>
            <dd>{dateTime(t.created_at)}</dd>
            {t.assignee ? (
              <>
                <dt>With</dt>
                <dd>{t.assignee.name}</dd>
              </>
            ) : null}
            {t.ci ? (
              <>
                <dt>Device</dt>
                <dd>{t.ci.name}</dd>
              </>
            ) : null}
            {t.resolution_code ? (
              <>
                <dt>Outcome</dt>
                <dd>{RESOLUTION[t.resolution_code]}</dd>
              </>
            ) : null}
          </dl>
          {articles.data?.length ? (
            <div>
              <div className="side-card__label">Related answers</div>
              <ul className="kb-list">
                {articles.data.map((a) => (
                  <li key={a.id}>
                    <Link to={`/kb/${a.id}`}>{a.name}</Link>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  );
}
