import { ArrowLeft } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { get, post, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { Button, ErrorNote, Field, Input, Select, Textarea } from "../../ui";
import { PersonPicker, type PersonOption } from "../../ui/pickers";
import type { Ticket } from "../desk/parts";
import { catalogueIcon } from "./Portal";

export type FormFieldDef = { key: string; label: string; type: string; required?: boolean; options?: string[]; help?: string | null };

export function FormFieldInput({
  def,
  value,
  onChange,
  error,
}: {
  def: FormFieldDef;
  value: unknown;
  onChange: (v: unknown) => void;
  error?: string;
}) {
  const label = (
    <>
      {def.label}
      {def.required ? null : <span className="faint" style={{ fontWeight: 400 }}> (optional)</span>}
    </>
  );
  if (def.type === "checkbox")
    return (
      <div className="field">
        <label className="check">
          <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} />
          {def.label}
        </label>
        {error ? <span className="field__error">{error}</span> : def.help ? <span className="field__hint">{def.help}</span> : null}
      </div>
    );
  return (
    <Field label={label} hint={def.help ?? undefined} error={error}>
      {(id) =>
        def.type === "textarea" ? (
          <Textarea id={id} rows={3} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
        ) : def.type === "select" ? (
          <Select id={id} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}>
            <option value="">Choose one</option>
            {def.options?.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </Select>
        ) : def.type === "person" ? (
          <PersonPicker id={id} value={(value as PersonOption) ?? null} onChange={(o) => onChange(o)} />
        ) : (
          <Input id={id} type={def.type === "date" ? "date" : def.type === "number" ? "number" : "text"} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
        )
      }
    </Field>
  );
}

export default function RequestItem() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const catalogue = useQuery({ queryKey: ["catalogue"], queryFn: () => get<Schemas["CatalogueOut"][]>("/catalogue") });
  const item = catalogue.data?.find((c) => String(c.id) === id);
  const [answers, setAnswers] = useState<Record<string, unknown>>({});
  const f = useForm({ details: "" });
  const [busy, setBusy] = useState(false);
  if (catalogue.error) return <div className="page"><ErrorNote error={catalogue.error} /></div>;
  if (catalogue.data && !item) return <div className="page"><h1>That isn't offered any more</h1><p className="muted"><Link to="/portal">Back to Get help</Link></p></div>;
  if (!item) return <div className="page" />;
  const fields = item.form as unknown as FormFieldDef[];
  const I = catalogueIcon(item.icon);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const clean: Record<string, unknown> = {};
      for (const fd of fields) {
        const v = answers[fd.key];
        clean[fd.key] = fd.type === "person" && v && typeof v === "object" ? (v as PersonOption).id : v;
      }
      const t = await post<Ticket>(`/catalogue/${item.id}/request`, { answers: clean, details: f.values.details });
      qc.invalidateQueries({ queryKey: ["tickets"] });
      nav(`/portal/tickets/${t.number}?new=1`);
    } catch (err) {
      f.fail(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page portal-form">
      <Link to="/portal" className="crumbs__back">
        <ArrowLeft size={14} /> Get help
      </Link>
      <div className="row" style={{ gap: 14, alignItems: "flex-start", marginTop: 8 }}>
        <span className="ask__icon ask__icon--lg">
          <I size={24} />
        </span>
        <div>
          <h1 className="portal-form__title" style={{ marginTop: 0 }}>
            {item.name}
          </h1>
          {item.summary ? <p className="muted" style={{ marginTop: 4 }}>{item.summary}</p> : null}
        </div>
      </div>
      <form className="stack portal-form__narrow" style={{ gap: 20, marginTop: 28 }} onSubmit={submit}>
        {fields.map((fd) => (
          <FormFieldInput
            key={fd.key}
            def={fd}
            value={answers[fd.key]}
            onChange={(v) => setAnswers({ ...answers, [fd.key]: v })}
            error={f.errors[`answers.${fd.key}`]}
          />
        ))}
        <Field label={<>Anything else <span className="faint" style={{ fontWeight: 400 }}>(optional)</span></>} error={f.errors.details}>
          {(fid) => <Textarea id={fid} rows={3} value={f.values.details} onChange={(e) => f.set("details", e.target.value)} />}
        </Field>
        {f.formError ? <div className="field__error">{f.formError}</div> : null}
        <div>
          <Button type="submit" variant="primary" size="lg" busy={busy}>
            Send request
          </Button>
        </div>
      </form>
    </div>
  );
}
