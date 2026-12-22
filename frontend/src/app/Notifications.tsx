import { Bell } from "@phosphor-icons/react";
import * as Popover from "@radix-ui/react-popover";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { get, post, type Page, type Schemas } from "../api/client";
import { ago } from "../lib/format";

type Note = Schemas["NotificationOut"];

export function NotificationBell() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const count = useQuery({
    queryKey: ["notifications", "count"],
    queryFn: () => get<{ count: number }>("/notifications/unread-count"),
    refetchInterval: 30_000,
  });
  const list = useQuery({ queryKey: ["notifications", "list"], queryFn: () => get<Page<Note>>("/notifications", { limit: 20 }) });
  const read = useMutation({
    mutationFn: (ids?: number[]) => post("/notifications/read", { ids: ids ?? null }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const n = count.data?.count ?? 0;
  return (
    <Popover.Root onOpenChange={(o) => o && qc.invalidateQueries({ queryKey: ["notifications", "list"] })}>
      <Popover.Trigger asChild>
        <button className="bell" aria-label={n ? `${n} unread notifications` : "Notifications"}>
          <Bell size={17} />
          {n ? <span className="bell__dot">{n > 9 ? "9+" : n}</span> : null}
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content className="notes" align="end" sideOffset={8}>
          <div className="notes__head">
            <b>Notifications</b>
            {n ? (
              <button className="notes__all" onClick={() => read.mutate(undefined)}>
                Mark all read
              </button>
            ) : null}
          </div>
          {list.data?.items.length ? (
            <ul className="notes__list">
              {list.data.items.map((x) => (
                <li key={x.id}>
                  <Popover.Close asChild>
                    <button
                      className={`note ${x.read_at ? "" : "is-unread"}`}
                      onClick={() => {
                        if (!x.read_at) read.mutate([x.id]);
                        if (x.link) nav(x.link);
                      }}
                    >
                      <span className="note__title">{x.title}</span>
                      {x.body ? <span className="note__body">{x.body}</span> : null}
                      <span className="note__when">{ago(x.created_at)}</span>
                    </button>
                  </Popover.Close>
                </li>
              ))}
            </ul>
          ) : (
            <div className="notes__empty">You're all caught up.</div>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
