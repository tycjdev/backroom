import { useMutation, useQueryClient } from "@tanstack/react-query";
import { patch } from "../api/client";
import { useSession } from "../app/session";
import { useForm } from "../app/useForm";
import { ROLE_LABEL } from "../lib/format";
import { Avatar, Badge, Button, Field, Input, PageHead, useToast } from "../ui";

export default function Me() {
  const { me } = useSession();
  const qc = useQueryClient();
  const toast = useToast();
  const profile = useForm({ name: me.name, title: me.title ?? "", phone: me.phone ?? "" });
  const pw = useForm({ current_password: "", new_password: "" });
  const saveProfile = useMutation({
    mutationFn: () => patch("/me", profile.values),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["me"] });
      toast("Profile saved");
    },
    onError: profile.fail,
  });
  const savePw = useMutation({
    mutationFn: () => patch("/me", pw.values),
    onSuccess: () => {
      pw.reset();
      toast("Password changed. Other devices were signed out.");
    },
    onError: pw.fail,
  });
  return (
    <div className="page page--narrow">
      <PageHead title="My profile" />
      <div className="stack">
        <section className="panel">
          <div className="panel__head">
            <Avatar name={me.name} size="lg" />
            <div style={{ flex: 1 }}>
              <h2>{me.name}</h2>
              <div className="muted">{me.email}</div>
            </div>
            <div className="row">
              {me.roles.map((r) => (
                <Badge key={r}>{ROLE_LABEL[r]}</Badge>
              ))}
            </div>
          </div>
          <div className="panel__body form-grid">
            <Field label="Name" error={profile.errors.name}>
              {(id) => <Input id={id} value={profile.values.name} onChange={(e) => profile.set("name", e.target.value)} />}
            </Field>
            <Field label="Job title" error={profile.errors.title}>
              {(id) => <Input id={id} value={profile.values.title} onChange={(e) => profile.set("title", e.target.value)} />}
            </Field>
            <Field label="Phone" error={profile.errors.phone}>
              {(id) => <Input id={id} value={profile.values.phone} onChange={(e) => profile.set("phone", e.target.value)} />}
            </Field>
          </div>
          <div className="panel__foot">
            <Button variant="primary" busy={saveProfile.isPending} onClick={() => saveProfile.mutate()}>
              Save profile
            </Button>
          </div>
        </section>
        <section className="panel">
          <div className="panel__head">
            <h2>Password</h2>
          </div>
          <div className="panel__body form-grid">
            <Field label="Current password" error={pw.errors.current_password}>
              {(id) => (
                <Input id={id} type="password" autoComplete="current-password" value={pw.values.current_password} onChange={(e) => pw.set("current_password", e.target.value)} />
              )}
            </Field>
            <Field label="New password" hint="At least 10 characters." error={pw.errors.new_password}>
              {(id) => (
                <Input id={id} type="password" autoComplete="new-password" value={pw.values.new_password} onChange={(e) => pw.set("new_password", e.target.value)} />
              )}
            </Field>
            {pw.formError ? <p className="field__error span-2">{pw.formError}</p> : null}
          </div>
          <div className="panel__foot">
            <Button busy={savePw.isPending} disabled={!pw.values.new_password} onClick={() => savePw.mutate()}>
              Change password
            </Button>
          </div>
        </section>
      </div>
    </div>
  );
}
