import { MagnifyingGlass, Plus, Tray } from "@phosphor-icons/react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { get, type Page } from "../../api/client";
import { useSession } from "../../app/session";
import { QUEUE_VIEWS } from "../../lib/desk";
import { ago } from "../../lib/format";
import { Avatar, Button, Empty, ErrorNote, Input, PageHead, Select, SkeletonRows, Tip } from "../../ui";
import { useDebounced } from "../../ui/pickers";
import { NewTicket } from "./NewTicket";
import { PriorityTag, Sla, TicketStatus, type TicketRow } from "./parts";

type Counts = Record<string, number>;

export function useQueueCounts(enabled = true) {
  return useQuery({
    queryKey: ["tickets", "counts"],
    queryFn: () => get<Counts>("/tickets/counts"),
    enabled,
    refetchInterval: 60_000,
  });
}

const EMPTY: Record<string, { title: string; body: string }> = {
  mine: { title: "Nothing on your plate", body: "Tickets assigned to you show up here. Pick one from Unassigned to get going." },
  unassigned: { title: "Every ticket has an owner", body: "New tickets for your groups land here first." },
  groups: { title: "Your groups are clear", body: "Open tickets for the groups you belong to show up here." },
  breaching: { title: "Nothing at risk", body: "Tickets that are past or near their resolve target show up here." },
  waiting: { title: "Nothing waiting", body: "Tickets paused for the requester or a supplier show up here." },
  open: { title: "No open tickets", body: "A quiet desk. Enjoy it." },
  resolved: { title: "Nothing resolved yet", body: "Resolved and closed tickets show up here." },
};

export default function Queue() {
  const nav = useNavigate();
  const { can } = useSession();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") ?? "mine";
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 250);
  const [type, setType] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const counts = useQueueCounts();
  const filters = { view: dq ? "all" : view, q: dq, ticket_type: type, sort: view === "resolved" ? "updated" : "priority" };
  const list = useQuery({
    queryKey: ["tickets", filters, cursor],
    queryFn: () => get<Page<TicketRow>>("/tickets", { ...filters, cursor, limit: 50 }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
  const current = QUEUE_VIEWS.find((v) => v.key === view) ?? QUEUE_VIEWS[0];

  return (
    <div className="page page--wide">
      <PageHead
        title="Service desk"
        sub="Incidents and requests from everyone in the organisation."
        actions={
          can("agent") ? (
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus size={15} weight="bold" /> Log a ticket
            </Button>
          ) : null
        }
      />
      <div className="queue">
        <nav className="queue__views" aria-label="Queues">
          {QUEUE_VIEWS.map((v) => (
            <button
              key={v.key}
              className={`queue__view ${v.key === view && !dq ? "is-on" : ""} ${v.key === "breaching" && counts.data?.breaching ? "is-hot" : ""}`}
              onClick={() => {
                setParams({ view: v.key }, { replace: true });
                setCursor(null);
                setQ("");
              }}
            >
              <span>{v.label}</span>
              {counts.data && v.key in counts.data ? <span className="queue__count num">{counts.data[v.key]}</span> : null}
            </button>
          ))}
        </nav>
        <section className="panel" style={{ minWidth: 0 }}>
          <div className="toolbar">
            <div className="search">
              <MagnifyingGlass size={15} />
              <Input
                placeholder="Search every ticket by number, title or text"
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  setCursor(null);
                }}
                aria-label="Search tickets"
              />
            </div>
            <Select style={{ width: 140, height: 30 }} value={type} onChange={(e) => setType(e.target.value)} aria-label="Type">
              <option value="">All types</option>
              <option value="incident">Incidents</option>
              <option value="request">Requests</option>
            </Select>
            <div className="spacer" />
            <span className="muted" style={{ fontSize: "var(--text-sm)" }}>
              {dq ? `Search results` : current.hint}
            </span>
          </div>
          {list.error ? <ErrorNote error={list.error} /> : null}
          {list.data && list.data.items.length === 0 ? (
            <Empty icon={<Tray size={22} />} title={dq ? "No tickets match that" : EMPTY[view]?.title ?? "Nothing here"}>
              {dq ? "Try a ticket number like INC-1042, or fewer words." : EMPTY[view]?.body}
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table table--tickets">
                <thead>
                  <tr>
                    <th style={{ width: 52 }}>Pri</th>
                    <th>Ticket</th>
                    <th>Status</th>
                    <th>Owner</th>
                    <th>Target</th>
                    <th style={{ textAlign: "right" }}>Updated</th>
                  </tr>
                </thead>
                {list.isLoading ? (
                  <SkeletonRows cols={6} />
                ) : (
                  <tbody>
                    {list.data?.items.map((t) => (
                      <tr key={t.id} className="is-link" onClick={() => nav(`/desk/${t.number}`)}>
                        <td>
                          <PriorityTag priority={t.priority} />
                        </td>
                        <td style={{ maxWidth: 0, width: "46%" }}>
                          <div className="ticket-cell">
                            <Link to={`/desk/${t.number}`} className="ticket-cell__title" onClick={(e) => e.stopPropagation()}>
                              {t.title}
                            </Link>
                            <div className="ticket-cell__meta">
                              <span className="mono">{t.ref}</span>
                              <span>{t.requester.name}</span>
                              {t.ci ? <span>{t.ci.tag ?? t.ci.name}</span> : null}
                            </div>
                          </div>
                        </td>
                        <td>
                          <TicketStatus status={t.status} />
                        </td>
                        <td>
                          {t.assignee ? (
                            <span className="row" style={{ gap: 6 }}>
                              <Avatar name={t.assignee.name} size="sm" />
                              <span className="truncate">{t.assignee.name.split(" ")[0]}</span>
                            </span>
                          ) : t.group ? (
                            <span className="muted">{t.group.name}</span>
                          ) : (
                            <span className="faint">Nobody yet</span>
                          )}
                        </td>
                        <td>
                          <Sla t={t} />
                        </td>
                        <td className="muted num" style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                          <Tip label={new Date(t.updated_at).toLocaleString()}>
                            <span>{ago(t.updated_at)}</span>
                          </Tip>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                )}
              </table>
            </div>
          )}
          {list.data && (list.data.next_cursor || cursor) ? (
            <div className="panel__foot row">
              <span className="muted num">{list.data.total.toLocaleString()} tickets</span>
              <div className="spacer" />
              <Button size="sm" disabled={!cursor} onClick={() => setCursor(null)}>
                First page
              </Button>
              <Button size="sm" disabled={!list.data.next_cursor} onClick={() => setCursor(list.data!.next_cursor)}>
                Next
              </Button>
            </div>
          ) : null}
        </section>
      </div>
      <NewTicket open={adding} onOpenChange={setAdding} onCreated={(n) => nav(`/desk/${n}`)} />
    </div>
  );
}
