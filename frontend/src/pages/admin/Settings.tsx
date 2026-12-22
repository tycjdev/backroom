import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, patch, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { Button, ErrorNote, Field, Input, PageHead, useToast } from "../../ui";

type S = Schemas["SettingsOut"];

function Form({ s }: { s: S }) {
  const qc = useQueryClient();
  const toast = useToast();
  const f = useForm({ org_name: s.org_name, timezone: s.timezone, currency: s.currency, alert_lead_days: s.alert_lead_days.join(", ") });
  const save = useMutation({
    mutationFn: () =>
      patch<S>("/settings", {
        org_name: f.values.org_name,
        timezone: f.values.timezone,
        currency: f.values.currency,
        alert_lead_days: f.values.alert_lead_days
          .split(",")
          .map((x) => Number(x.trim()))
          .filter((x) => !Number.isNaN(x) && x > 0),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["setup-status"] });
      toast("Settings saved");
    },
    onError: f.fail,
  });
  return (
    <section className="panel">
      <div className="panel__body stack">
        <Field label="Organisation name" error={f.errors.org_name}>
          {(id) => <Input id={id} value={f.values.org_name} onChange={(e) => f.set("org_name", e.target.value)} />}
        </Field>
        <div className="form-grid">
          <Field label="Time zone" hint="Used for SLA business hours and schedules." error={f.errors.timezone}>
            {(id) => <Input id={id} value={f.values.timezone} onChange={(e) => f.set("timezone", e.target.value)} />}
          </Field>
          <Field label="Currency" error={f.errors.currency}>
            {(id) => <Input id={id} maxLength={3} value={f.values.currency} onChange={(e) => f.set("currency", e.target.value.toUpperCase())} />}
          </Field>
        </div>
        <Field label="Alert lead times, in days" hint="Warranty, renewal and refresh alerts appear this many days ahead." error={f.errors.alert_lead_days}>
          {(id) => <Input id={id} value={f.values.alert_lead_days} onChange={(e) => f.set("alert_lead_days", e.target.value)} />}
        </Field>
        {f.formError ? <p className="field__error">{f.formError}</p> : null}
      </div>
      <div className="panel__foot">
        <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}>
          Save settings
        </Button>
      </div>
    </section>
  );
}

export default function Settings() {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => get<S>("/settings") });
  return (
    <div className="page page--narrow">
      <PageHead title="Settings" sub="Organisation-wide defaults." />
      {q.error ? <ErrorNote error={q.error} /> : null}
      {q.data ? <Form s={q.data} /> : null}
    </div>
  );
}
