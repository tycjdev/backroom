import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { post } from "../api/client";
import { Button, Field, Input, Select } from "../ui";
import { AuthLayout } from "./AuthLayout";
import { useRefreshSession } from "./session";
import { useForm } from "./useForm";

const ZONES = [
  "Asia/Manila",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Asia/Kolkata",
  "Asia/Dubai",
  "Australia/Sydney",
  "Europe/London",
  "Europe/Berlin",
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "UTC",
];
// Start on the zone this computer is in, whether or not it is one of the common ones above.
const HERE = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
if (!ZONES.includes(HERE)) ZONES.unshift(HERE);

export function SetupPage() {
  const refresh = useRefreshSession();
  const f = useForm({ org_name: "", name: "", email: "", password: "", timezone: HERE, currency: "USD", starter: true });
  const m = useMutation({ mutationFn: () => post("/setup", f.values), onSuccess: refresh, onError: f.fail });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    m.mutate();
  };
  return (
    <AuthLayout>
      <h1 className="auth__title">Set up Backroom</h1>
      <p className="auth__lead">Name your organisation and create the first admin account. You can invite your team next.</p>
      <form className="stack" onSubmit={submit} noValidate>
        <Field label="Organisation" error={f.errors.org_name}>
          {(id) => (
            <Input id={id} value={f.values.org_name} onChange={(e) => f.set("org_name", e.target.value)} placeholder="Acme Philippines" autoFocus required />
          )}
        </Field>
        <Field label="Your name" error={f.errors.name}>
          {(id) => <Input id={id} value={f.values.name} onChange={(e) => f.set("name", e.target.value)} autoComplete="name" required />}
        </Field>
        <Field label="Work email" error={f.errors.email}>
          {(id) => (
            <Input id={id} type="email" value={f.values.email} onChange={(e) => f.set("email", e.target.value)} autoComplete="email" required />
          )}
        </Field>
        <Field label="Password" hint="At least 10 characters." error={f.errors.password}>
          {(id) => (
            <Input id={id} type="password" value={f.values.password} onChange={(e) => f.set("password", e.target.value)} autoComplete="new-password" required />
          )}
        </Field>
        <div className="form-grid">
          <Field label="Time zone">
            {(id) => (
              <Select id={id} value={f.values.timezone} onChange={(e) => f.set("timezone", e.target.value)}>
                {ZONES.map((z) => (
                  <option key={z}>{z}</option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Currency" error={f.errors.currency}>
            {(id) => (
              <Input id={id} value={f.values.currency} maxLength={3} onChange={(e) => f.set("currency", e.target.value.toUpperCase())} />
            )}
          </Field>
        </div>
        <label className="check check--top">
          <input type="checkbox" checked={f.values.starter} onChange={(e) => f.set("starter", e.target.checked)} />
          <span>
            Start with a ready-made service desk
            <small>A Service Desk group, six categories and four request forms. You can change them later.</small>
          </span>
        </label>
        {f.formError ? <p className="field__error">{f.formError}</p> : null}
        <Button type="submit" variant="primary" size="lg" block busy={m.isPending}>
          Create admin account
        </Button>
      </form>
    </AuthLayout>
  );
}

export function LoginPage({ org }: { org: string }) {
  const refresh = useRefreshSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => post("/auth/login", { email, password }),
    onSuccess: refresh,
    onError: (e: Error) => setError(e.message),
  });
  return (
    <AuthLayout>
      <h1 className="auth__title">Sign in</h1>
      <p className="auth__lead">to {org}</p>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          m.mutate();
        }}
      >
        <Field label="Email">
          {(id) => <Input id={id} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" autoFocus big />}
        </Field>
        <Field label="Password">
          {(id) => (
            <Input id={id} type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" big />
          )}
        </Field>
        {error ? (
          <p className="field__error" role="alert">
            {error}
          </p>
        ) : null}
        <Button type="submit" variant="primary" size="lg" block busy={m.isPending} disabled={!email || !password}>
          Sign in
        </Button>
        <details className="auth__help">
          <summary>Can't sign in?</summary>
          <p>
            Ask your IT admin to set a new password for you under People. If you are the only admin, reset it on the server with{" "}
            <code>python -m backroom.reset_password</code>.
          </p>
        </details>
      </form>
    </AuthLayout>
  );
}
