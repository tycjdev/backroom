import { MagnifyingGlass, Plus, UsersThree } from "@phosphor-icons/react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { get, patch, post, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { useForm } from "../../app/useForm";
import { ago, ROLE_LABEL } from "../../lib/format";
import { Avatar, Badge, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, Select, SkeletonRows, useToast } from "../../ui";

type User = Schemas["UserOut"];
type Department = Schemas["DepartmentOut"];
const ROLES = ["admin", "agent", "approver", "employee", "auditor"] as const;
const ROLE_HELP: Record<string, string> = {
  admin: "Everything, including people and settings",
  agent: "Works tickets, problems, changes and assets",
  approver: "Approves changes and sees reports",
  employee: "Raises requests and sees their own devices",
  auditor: "Reads everything, changes nothing",
};

function RolePicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="role-picker">
      {ROLES.map((r) => (
        <label key={r} className={`role-opt ${value.includes(r) ? "is-on" : ""}`}>
          <input
            type="checkbox"
            checked={value.includes(r)}
            onChange={(e) => onChange(e.target.checked ? [...value, r] : value.filter((x) => x !== r))}
          />
          <span>
            <strong>{ROLE_LABEL[r]}</strong>
            <small>{ROLE_HELP[r]}</small>
          </span>
        </label>
      ))}
    </div>
  );
}

function PersonDialog({ open, onClose, user }: { open: boolean; onClose: () => void; user: User | null }) {
  const qc = useQueryClient();
  const toast = useToast();
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => get<Department[]>("/departments") });
  const initial = {
    name: user?.name ?? "",
    email: user?.email ?? "",
    title: user?.title ?? "",
    department_id: user?.department?.id ? String(user.department.id) : "",
    roles: user?.roles ?? ["employee"],
    password: "",
  };
  const f = useForm(initial);
  const m = useMutation({
    mutationFn: () => {
      const body = {
        name: f.values.name,
        email: f.values.email,
        title: f.values.title || null,
        department_id: f.values.department_id ? Number(f.values.department_id) : null,
        roles: f.values.roles,
        ...(f.values.password ? { password: f.values.password } : {}),
      };
      return user ? patch<User>(`/users/${user.id}`, body) : post<User>("/users", body);
    },
    onSuccess: (u) => {
      qc.invalidateQueries({ queryKey: ["users"] });
      toast(user ? `Saved ${u.name}` : `Added ${u.name}`);
      onClose();
    },
    onError: f.fail,
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => !v && onClose()}
      title={user ? `Edit ${user.name}` : "Add a person"}
      description={user ? undefined : "They can sign in once you set a password, or later through single sign-on."}
      wide
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={m.isPending} onClick={() => m.mutate()}>
            {user ? "Save" : "Add person"}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label="Name" error={f.errors.name}>
          {(id) => <Input id={id} value={f.values.name} onChange={(e) => f.set("name", e.target.value)} autoFocus />}
        </Field>
        <Field label="Email" error={f.errors.email}>
          {(id) => <Input id={id} type="email" value={f.values.email} onChange={(e) => f.set("email", e.target.value)} />}
        </Field>
        <Field label="Job title" error={f.errors.title}>
          {(id) => <Input id={id} value={f.values.title} onChange={(e) => f.set("title", e.target.value)} />}
        </Field>
        <Field label="Department" error={f.errors.department_id}>
          {(id) => (
            <Select id={id} value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)}>
              <option value="">None</option>
              {depts.data?.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field className="span-2" label="Roles" error={f.errors.roles}>
          {() => <RolePicker value={f.values.roles} onChange={(v) => f.set("roles", v)} />}
        </Field>
        <Field
          className="span-2"
          label={user ? "Reset password" : "Password"}
          hint={user ? "Leave empty to keep their current password." : "Optional. At least 10 characters."}
          error={f.errors.password}
        >
          {(id) => (
            <Input id={id} type="password" autoComplete="new-password" value={f.values.password} onChange={(e) => f.set("password", e.target.value)} />
          )}
        </Field>
      </div>
      {f.formError ? <p className="field__error">{f.formError}</p> : null}
    </Dialog>
  );
}

export default function People() {
  const { me } = useSession();
  const [params] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [role, setRole] = useState("");
  const [active, setActive] = useState("true");
  const [cursor, setCursor] = useState<string | null>(null);
  const [editing, setEditing] = useState<User | null>(null);
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({
    queryKey: ["users", q, role, active, cursor],
    queryFn: () => get<Page<User>>("/users", { q, role, active: active === "all" ? undefined : active, cursor, limit: 50 }),
    placeholderData: keepPreviousData,
  });
  const toggle = useMutation({
    mutationFn: (u: User) => patch<User>(`/users/${u.id}`, { is_active: !u.is_active }),
    onSuccess: (u) => {
      qc.invalidateQueries({ queryKey: ["users"] });
      toast(u.is_active ? `${u.name} can sign in again` : `${u.name} is deactivated`);
    },
    onError: (e: Error) => toast(e.message, "error"),
  });

  return (
    <div className="page">
      <PageHead
        title="People"
        sub="Everyone who can sign in to Backroom, and what their roles let them do."
        actions={
          <Button
            variant="primary"
            onClick={() => {
              setEditing(null);
              setOpen(true);
            }}
          >
            <Plus size={15} weight="bold" /> Add person
          </Button>
        }
      />
      <section className="panel">
        <div className="toolbar">
          <div className="search">
            <MagnifyingGlass size={15} />
            <Input
              placeholder="Search name or email"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setCursor(null);
              }}
              aria-label="Search people"
            />
          </div>
          <Select style={{ width: 150, height: 30 }} value={role} onChange={(e) => { setRole(e.target.value); setCursor(null); }} aria-label="Role">
            <option value="">All roles</option>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </Select>
          <Select style={{ width: 140, height: 30 }} value={active} onChange={(e) => { setActive(e.target.value); setCursor(null); }} aria-label="Status">
            <option value="true">Active</option>
            <option value="false">Deactivated</option>
            <option value="all">Everyone</option>
          </Select>
          <div className="spacer" />
          <span className="muted num">{list.data ? `${list.data.total} ${list.data.total === 1 ? "person" : "people"}` : ""}</span>
        </div>
        {list.error ? <ErrorNote error={list.error} /> : null}
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Roles</th>
                <th>Department</th>
                <th>Last sign-in</th>
                <th className="t-shrink" />
              </tr>
            </thead>
            {list.isLoading ? (
              <SkeletonRows cols={5} />
            ) : (
              <tbody>
                {list.data?.items.map((u) => (
                  <tr
                    key={u.id}
                    className="is-link"
                    onClick={() => {
                      setEditing(u);
                      setOpen(true);
                    }}
                  >
                    <td>
                      <div className="row" style={{ gap: 10 }}>
                        <Avatar name={u.name} />
                        <div>
                          <div style={{ fontWeight: 500 }}>
                            {u.name} {!u.is_active ? <Badge>Deactivated</Badge> : null}
                          </div>
                          <div className="muted" style={{ fontSize: "var(--text-sm)" }}>
                            {u.email}
                            {u.title ? ` · ${u.title}` : ""}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td>
                      <div className="row" style={{ gap: 4, flexWrap: "wrap" }}>
                        {u.roles.map((r) => (
                          <Badge key={r} tone={r === "admin" ? "accent" : "neutral"}>
                            {ROLE_LABEL[r]}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="muted">{u.department?.name ?? "—"}</td>
                    <td className="muted num">{ago(u.last_login_at)}</td>
                    <td className="t-shrink">
                      {u.id === me.id ? <span className="faint" style={{ fontSize: "var(--text-sm)" }}>You</span> : <Button
                        size="sm"
                        variant="ghost"
                        onClick={(e) => {
                          e.stopPropagation();
                          toggle.mutate(u);
                        }}
                      >
                        {u.is_active ? "Deactivate" : "Reactivate"}
                      </Button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
        {list.data && list.data.items.length === 0 ? (
          <Empty icon={<UsersThree size={28} />} title="No one matches">
            Try another name, or clear the filters.
          </Empty>
        ) : null}
        {list.data?.next_cursor || cursor ? (
          <div className="panel__foot">
            <Button size="sm" disabled={!cursor} onClick={() => setCursor(null)}>
              First page
            </Button>
            <Button size="sm" disabled={!list.data?.next_cursor} onClick={() => setCursor(list.data?.next_cursor ?? null)}>
              Next page
            </Button>
          </div>
        ) : null}
      </section>
      {open ? <PersonDialog key={editing?.id ?? "new"} open onClose={() => setOpen(false)} user={editing} /> : null}
    </div>
  );
}
