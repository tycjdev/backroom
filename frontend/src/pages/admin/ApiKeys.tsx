import { Copy, Key, Plus } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del, get, post, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { ago, dateTime } from "../../lib/format";
import { Badge, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, SkeletonRows, useToast } from "../../ui";

type ApiKey = Schemas["ApiKeyOut"];
type Created = Schemas["ApiKeyCreated"];

export default function ApiKeys() {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["api-keys"], queryFn: () => get<ApiKey[]>("/api-keys") });
  const [open, setOpen] = useState(false);
  const [created, setCreated] = useState<Created | null>(null);
  const f = useForm({ name: "" });
  const create = useMutation({
    mutationFn: () => post<Created>("/api-keys", f.values),
    onSuccess: (k) => {
      setCreated(k);
      qc.invalidateQueries({ queryKey: ["api-keys"] });
    },
    onError: f.fail,
  });
  const revoke = useMutation({
    mutationFn: (k: ApiKey) => del(`/api-keys/${k.id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["api-keys"] });
      toast("Key revoked");
    },
  });
  const close = () => {
    setOpen(false);
    setCreated(null);
    f.reset();
  };
  return (
    <div className="page page--narrow">
      <PageHead
        title="API keys"
        sub={
          <>
            Keys let scripts use the{" "}
            <a className="link" href="/docs" target="_blank" rel="noreferrer">
              Backroom API
            </a>{" "}
            with your permissions. Treat them like passwords.
          </>
        }
        actions={
          <Button variant="primary" onClick={() => setOpen(true)}>
            <Plus size={15} weight="bold" /> New key
          </Button>
        }
      />
      <section className="panel">
        {list.error ? <ErrorNote error={list.error} /> : null}
        <div className="table-wrap"><table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Key</th>
              <th>Created</th>
              <th>Last used</th>
              <th className="t-shrink" />
            </tr>
          </thead>
          {list.isLoading ? (
            <SkeletonRows cols={5} rows={3} />
          ) : (
            <tbody>
              {list.data?.map((k) => (
                <tr key={k.id}>
                  <td style={{ fontWeight: 500 }}>{k.name}</td>
                  <td>
                    <span className="tag">{k.prefix}…</span>
                  </td>
                  <td className="muted">{dateTime(k.created_at)}</td>
                  <td className="muted">{ago(k.last_used_at)}</td>
                  <td className="t-shrink">
                    {k.revoked_at ? (
                      <Badge>Revoked</Badge>
                    ) : (
                      <Button size="sm" variant="danger" onClick={() => revoke.mutate(k)}>
                        Revoke
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table></div>
        {list.data?.length === 0 ? (
          <Empty icon={<Key size={28} />} title="No API keys">
            Create one for an inventory script, a monitoring tool or a reporting job.
          </Empty>
        ) : null}
      </section>
      {open ? (
        <Dialog
          open
          onOpenChange={(v) => !v && close()}
          title={created ? "Copy your key now" : "New API key"}
          description={created ? "This is the only time Backroom shows the full key." : "Name it after the script or system that will use it."}
          footer={
            created ? (
              <Button variant="primary" onClick={close}>
                Done
              </Button>
            ) : (
              <>
                <Button onClick={close}>Cancel</Button>
                <Button variant="primary" busy={create.isPending} onClick={() => create.mutate()}>
                  Create key
                </Button>
              </>
            )
          }
        >
          {created ? (
            <div className="secret">
              <code className="mono">{created.key}</code>
              <Button
                size="sm"
                onClick={() => {
                  navigator.clipboard?.writeText(created.key);
                  toast("Copied");
                }}
              >
                <Copy size={14} /> Copy
              </Button>
            </div>
          ) : (
            <Field label="Name" error={f.errors.name}>
              {(id) => <Input id={id} value={f.values.name} onChange={(e) => f.set("name", e.target.value)} placeholder="Nightly inventory export" autoFocus />}
            </Field>
          )}
        </Dialog>
      ) : null}
    </div>
  );
}
