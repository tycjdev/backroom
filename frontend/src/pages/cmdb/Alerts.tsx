import { Bell, CheckCircle } from "@phosphor-icons/react";
import * as Menu from "@radix-ui/react-dropdown-menu";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get, patch, post, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { ALERT_KIND, daysUntil } from "../../lib/labels";
import { Badge, Button, Empty, ErrorNote, PageHead, useToast } from "../../ui";

type Alert = Schemas["AlertOut"];

function when(iso: string | null | undefined) {
  const d = daysUntil(iso);
  if (d === null) return "";
  if (d < 0) return `${-d} days overdue`;
  if (d === 0) return "Today";
  return `in ${d} days`;
}

export default function Alerts() {
  const { can } = useSession();
  const qc = useQueryClient();
  const toast = useToast();
  const [view, setView] = useState<"open" | "snoozed" | "done">("open");
  const list = useQuery({ queryKey: ["alerts", view], queryFn: () => get<Alert[]>("/alerts", { status: view }) });
  const act = useMutation({
    mutationFn: ({ a, action, days }: { a: Alert; action: string; days?: number }) => patch<Alert>(`/alerts/${a.id}`, { action, snooze_days: days }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts"] }),
  });
  const scan = useMutation({
    mutationFn: () => post<{ opened: number; resolved: number }>("/alerts/scan"),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["alerts"] });
      toast(r.opened || r.resolved ? `${r.opened} new, ${r.resolved} resolved` : "Nothing new");
    },
  });
  return (
    <div className="page page--narrow">
      <PageHead
        title="Alerts"
        sub="Warranties, renewals and replacements coming up, checked every morning."
        actions={can("agent") ? <Button onClick={() => scan.mutate()} busy={scan.isPending}>Check now</Button> : null}
      />
      <div className="segmented" style={{ marginBottom: 16 }}>
        {(["open", "snoozed", "done"] as const).map((v) => (
          <button key={v} className={view === v ? "is-on" : ""} onClick={() => setView(v)}>
            {v === "open" ? "Open" : v === "snoozed" ? "Snoozed" : "Closed"}
          </button>
        ))}
      </div>
      {list.error ? <ErrorNote error={list.error} /> : null}
      <section className="panel">
        {list.data?.length === 0 ? (
          <Empty icon={view === "open" ? <CheckCircle size={28} /> : <Bell size={28} />} title={view === "open" ? "Nothing needs attention" : "Nothing here"}>
            {view === "open" ? "Backroom checks warranties, renewals and refresh dates every morning." : null}
          </Empty>
        ) : null}
        <ul className="alert-list">
          {list.data?.map((a) => {
            const k = ALERT_KIND[a.kind];
            const overdue = (daysUntil(a.due_date) ?? 1) < 0;
            const to = a.ci ? `/items/${a.ci.id}` : a.licence ? `/licences/${a.licence.id}` : "#";
            return (
              <li key={a.id} className="alert-row">
                <Badge tone={k.tone}>{k.label}</Badge>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <Link to={to} className="alert-row__msg">
                    {a.message}
                  </Link>
                  <div className={`alert-row__when ${overdue ? "is-overdue" : ""}`}>{when(a.due_date)}</div>
                </div>
                {can("agent") && view !== "done" ? (
                  <div className="row">
                    <Menu.Root>
                      <Menu.Trigger asChild>
                        <Button size="sm" variant="ghost">
                          Snooze
                        </Button>
                      </Menu.Trigger>
                      <Menu.Portal>
                        <Menu.Content className="menu" align="end">
                          {[7, 30, 90].map((d) => (
                            <Menu.Item key={d} className="menu__item" onSelect={() => act.mutate({ a, action: "snooze", days: d })}>
                              For {d} days
                            </Menu.Item>
                          ))}
                        </Menu.Content>
                      </Menu.Portal>
                    </Menu.Root>
                    <Button size="sm" onClick={() => act.mutate({ a, action: "close" })}>
                      Close
                    </Button>
                  </div>
                ) : null}
                {can("agent") && view === "done" ? (
                  <Button size="sm" variant="ghost" onClick={() => act.mutate({ a, action: "reopen" })}>
                    Reopen
                  </Button>
                ) : null}
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
