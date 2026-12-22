import { Plus, UserCircle } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del, get, patch, post, type Page, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { Avatar, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, Textarea, useToast } from "../../ui";

type Group = Schemas["GroupOut"];
type User = Schemas["UserOut"];

function GroupDialog({ group, onClose }: { group: Group | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const staff = useQuery({
    queryKey: ["users", "staff"],
    queryFn: () => get<Page<User>>("/users", { role: "agent", limit: 200 }),
  });
  const f = useForm({
    name: group?.name ?? "",
    description: group?.description ?? "",
    email: group?.email ?? "",
    member_ids: group?.members.map((m) => m.id) ?? ([] as number[]),
  });
  const save = useMutation({
    mutationFn: () => {
      const body = { ...f.values, description: f.values.description || null, email: f.values.email || null };
      return group ? patch<Group>(`/groups/${group.id}`, body) : post<Group>("/groups", body);
    },
    onSuccess: (g) => {
      qc.invalidateQueries({ queryKey: ["groups"] });
      toast(`Saved ${g.name}`);
      onClose();
    },
    onError: f.fail,
  });
  const remove = useMutation({
    mutationFn: () => del(`/groups/${group!.id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["groups"] });
      toast(`Removed ${group!.name}`);
      onClose();
    },
    onError: (e: Error) => f.setFormError(e.message),
  });
  const toggle = (id: number) =>
    f.set("member_ids", f.values.member_ids.includes(id) ? f.values.member_ids.filter((x) => x !== id) : [...f.values.member_ids, id]);
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && onClose()}
      title={group ? `Edit ${group.name}` : "New group"}
      description="Tickets are assigned to groups, then to a person in the group."
      wide
      footer={
        <>
          {group ? (
            <Button variant="danger" onClick={() => remove.mutate()} busy={remove.isPending} style={{ marginRight: "auto" }}>
              Remove group
            </Button>
          ) : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={() => save.mutate()} busy={save.isPending}>
            Save
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label="Name" error={f.errors.name}>
          {(id) => <Input id={id} value={f.values.name} onChange={(e) => f.set("name", e.target.value)} autoFocus placeholder="Service Desk" />}
        </Field>
        <Field label="Shared mailbox" hint="Optional" error={f.errors.email}>
          {(id) => <Input id={id} value={f.values.email} onChange={(e) => f.set("email", e.target.value)} placeholder="servicedesk@acme.ph" />}
        </Field>
        <Field className="span-2" label="What this group handles" error={f.errors.description}>
          {(id) => <Textarea id={id} rows={2} value={f.values.description} onChange={(e) => f.set("description", e.target.value)} />}
        </Field>
        <Field className="span-2" label={`Members (${f.values.member_ids.length})`} hint="Only people with the agent role can join a group." error={f.errors.member_ids}>
          {() => (
            <div className="member-grid">
              {staff.data?.items.map((u) => (
                <label key={u.id} className={`member ${f.values.member_ids.includes(u.id) ? "is-on" : ""}`}>
                  <input type="checkbox" checked={f.values.member_ids.includes(u.id)} onChange={() => toggle(u.id)} />
                  <Avatar name={u.name} size="sm" />
                  <span>{u.name}</span>
                </label>
              ))}
              {staff.data?.items.length === 0 ? <span className="muted">No agents yet. Give someone the agent role first.</span> : null}
            </div>
          )}
        </Field>
      </div>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

export default function Groups() {
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<Group[]>("/groups") });
  const [editing, setEditing] = useState<Group | null | undefined>(undefined);
  return (
    <div className="page">
      <PageHead
        title="Groups"
        sub="Assignment groups such as Service Desk, Network and End-user Computing."
        actions={
          <Button variant="primary" onClick={() => setEditing(null)}>
            <Plus size={15} weight="bold" /> New group
          </Button>
        }
      />
      {groups.error ? <ErrorNote error={groups.error} /> : null}
      <div className="card-grid">
        {groups.data?.map((g) => (
          <button key={g.id} className="panel group-card" onClick={() => setEditing(g)}>
            <div className="row">
              <h2 style={{ flex: 1 }}>{g.name}</h2>
              <span className="muted num">{g.members.length}</span>
            </div>
            <p className="muted group-card__desc">{g.description || "No description yet."}</p>
            <div className="avatar-stack">
              {g.members.slice(0, 6).map((m) => (
                <Avatar key={m.id} name={m.name} />
              ))}
              {g.members.length > 6 ? <span className="muted">+{g.members.length - 6}</span> : null}
            </div>
          </button>
        ))}
      </div>
      {groups.data && groups.data.length === 0 ? (
        <section className="panel">
          <Empty
            icon={<UserCircle size={28} />}
            title="No groups yet"
            action={
              <Button variant="primary" onClick={() => setEditing(null)}>
                Create the first group
              </Button>
            }
          >
            Most teams start with Service Desk, then add groups for network, servers and end-user computing.
          </Empty>
        </section>
      ) : null}
      {editing !== undefined ? <GroupDialog key={editing?.id ?? "new"} group={editing} onClose={() => setEditing(undefined)} /> : null}
    </div>
  );
}
