import { Laptop } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post, type Schemas } from "../../api/client";
import { date } from "../../lib/format";
import { TYPE_LABEL } from "../../lib/labels";
import { Badge, Button, Empty, PageHead, useToast } from "../../ui";

interface Mine {
  devices: { assignment: Schemas["AssignmentOut"]; item: Schemas["CIOut"] }[];
  licences: { seat_id: number; assigned_at: string; licence: string; product: string; publisher: string }[];
}

export default function MyDevices() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["my-devices"], queryFn: () => get<Mine>("/me/devices") });
  const ack = useMutation({
    mutationFn: (id: number) => post(`/assignments/${id}/acknowledge`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["my-devices"] });
      toast("Thanks. IT can see you have it.");
    },
  });
  return (
    <div className="page page--narrow">
      <PageHead title="My devices" sub="What IT has given you, and the software licensed to you." />
      <div className="stack">
        {q.data?.devices.length === 0 ? (
          <section className="panel">
            <Empty icon={<Laptop size={28} />} title="No devices yet">When IT gives you a laptop or phone, it shows up here.</Empty>
          </section>
        ) : null}
        {q.data?.devices.map(({ assignment: a, item }) => (
          <section key={a.id} className="panel device-card">
            <div className="device-card__icon">
              <Laptop size={22} />
            </div>
            <div style={{ flex: 1 }}>
              <h2>{item.name}</h2>
              <div className="muted">
                {TYPE_LABEL[item.ci_type]}
                {item.tag ? ` · ${item.tag}` : ""}
                {item.serial ? ` · SN ${item.serial}` : ""}
              </div>
              <div className="muted" style={{ fontSize: "var(--text-sm)", marginTop: 6 }}>
                Yours since {date(a.checked_out_at)}
                {a.expected_return ? ` · due back ${date(a.expected_return)}` : ""}
                {item.warranty_end ? ` · warranty to ${date(item.warranty_end)}` : ""}
              </div>
            </div>
            {a.acknowledged_at ? (
              <Badge tone="green">Confirmed</Badge>
            ) : (
              <Button variant="primary" busy={ack.isPending} onClick={() => ack.mutate(a.id)}>
                I have it
              </Button>
            )}
          </section>
        ))}
        {q.data?.licences.length ? (
          <section className="panel">
            <div className="panel__head">
              <h2>Software licensed to you</h2>
            </div>
            <div className="table-wrap"><table className="table">
              <tbody>
                {q.data.licences.map((l) => (
                  <tr key={l.seat_id}>
                    <td style={{ fontWeight: 500 }}>{l.product}</td>
                    <td className="muted">{l.publisher}</td>
                    <td className="muted">Since {date(l.assigned_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </section>
        ) : null}
      </div>
    </div>
  );
}
