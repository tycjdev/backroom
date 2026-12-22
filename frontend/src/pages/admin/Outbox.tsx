import { EnvelopeSimple } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { get, type Page, type Schemas } from "../../api/client";
import { ago, dateTime } from "../../lib/format";
import { Badge, Dialog, Empty, ErrorNote, PageHead, SkeletonRows, type Tone } from "../../ui";

type Mail = Schemas["EmailOut"];
const TONE: Record<string, [string, Tone]> = {
  queued: ["Queued", "blue"],
  sent: ["Sent", "green"],
  logged: ["Logged only", "neutral"],
  failed: ["Failed", "red"],
};

export default function Outbox() {
  const list = useQuery({ queryKey: ["emails"], queryFn: () => get<Page<Mail>>("/emails", { limit: 100 }), refetchInterval: 15_000 });
  const [open, setOpen] = useState<Mail | null>(null);
  const logged = list.data?.items.some((m) => m.status === "logged");
  return (
    <div className="page">
      <PageHead title="Email outbox" sub="Every email Backroom sends, newest first." />
      {logged ? (
        <div className="quiet-box" style={{ marginBottom: 12 }}>
          No mail server is set, so emails are written here instead of sent. Set the BACKROOM_SMTP_ values to send them for real.
        </div>
      ) : null}
      <section className="panel">
        {list.error ? <ErrorNote error={list.error} /> : null}
        {list.data && !list.data.items.length ? (
          <Empty icon={<EnvelopeSimple size={22} />} title="No email yet">
            Requesters get an email when a ticket is raised, answered or resolved.
          </Empty>
        ) : (
          <div className="table-wrap"><table className="table">
            <thead>
              <tr>
                <th>To</th>
                <th>Subject</th>
                <th>Status</th>
                <th style={{ textAlign: "right" }}>When</th>
              </tr>
            </thead>
            {list.isLoading ? (
              <SkeletonRows cols={4} />
            ) : (
              <tbody>
                {list.data?.items.map((m) => (
                  <tr key={m.id} className="is-link" onClick={() => setOpen(m)}>
                    <td className="mono" style={{ fontSize: "var(--text-sm)" }}>{m.to_addr}</td>
                    <td>{m.subject}</td>
                    <td>
                      <Badge tone={TONE[m.status]?.[1] ?? "neutral"} dot>
                        {TONE[m.status]?.[0] ?? m.status}
                      </Badge>
                    </td>
                    <td className="muted num" style={{ textAlign: "right", whiteSpace: "nowrap" }}>{ago(m.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            )}
          </table></div>
        )}
      </section>
      <Dialog open={!!open} onOpenChange={(v) => !v && setOpen(null)} wide title={open?.subject ?? ""} description={open ? `To ${open.to_addr} · ${dateTime(open.created_at)}` : undefined}>
        {open?.error ? <div className="field__error" style={{ marginBottom: 10 }}>{open.error}</div> : null}
        <pre className="mail-body">{open?.body}</pre>
      </Dialog>
    </div>
  );
}
