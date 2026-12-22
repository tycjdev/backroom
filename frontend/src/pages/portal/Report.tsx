import { ArrowLeft, BookOpenText, CheckCircle, Paperclip, X } from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { get, post, upload, type Schemas } from "../../api/client";
import { useForm } from "../../app/useForm";
import { TYPE_LABEL } from "../../lib/labels";
import { Button, Field, Input, Textarea } from "../../ui";
import { useDebounced } from "../../ui/pickers";
import type { Ticket } from "../desk/parts";

type MyDevices = { devices: { item: Schemas["CIOut"] }[] };

const HOW_BAD = [
  { urgency: 1, label: "I can't work", sub: "Nothing gets done until this is fixed" },
  { urgency: 2, label: "It slows me down", sub: "I can work around it for now" },
  { urgency: 3, label: "It's a nuisance", sub: "Fix it when you can" },
];
const WHO = [
  { impact: 3, label: "Just me" },
  { impact: 2, label: "A few of us" },
  { impact: 1, label: "My whole team or more" },
];

function Choice({ on, onClick, label, sub }: { on: boolean; onClick: () => void; label: string; sub?: string }) {
  return (
    <button type="button" role="radio" aria-checked={on} className={`choice ${on ? "is-on" : ""}`} onClick={onClick}>
      <span className="choice__dot" />
      <span>
        <span className="choice__label">{label}</span>
        {sub ? <span className="choice__sub">{sub}</span> : null}
      </span>
    </button>
  );
}

export default function Report() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const f = useForm({ title: params.get("title") ?? "", description: "", urgency: 3, impact: 3, ci_id: 0 });
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const v = f.values;
  const devices = useQuery({ queryKey: ["me", "devices"], queryFn: () => get<MyDevices>("/me/devices") });
  const dq = useDebounced(`${v.title} ${v.description.slice(0, 160)}`.trim(), 400);
  const suggest = useQuery({
    queryKey: ["kb-suggest", dq],
    queryFn: () => get<Schemas["ArticleRow"][]>("/kb/suggest", { q: dq }),
    enabled: dq.length > 6,
  });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const t = await post<Ticket>("/tickets", {
        ticket_type: "incident",
        title: v.title,
        description: v.description,
        urgency: v.urgency,
        impact: v.impact,
        ci_id: v.ci_id || null,
      });
      for (const file of files) await upload(`/tickets/${t.number}/attachments`, file);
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
      <h1 className="portal-form__title">Tell us what's wrong</h1>
      <p className="muted" style={{ marginTop: 4 }}>
        A person in IT reads every one of these. You'll get an email with a ticket number.
      </p>
      <div className="portal-form__grid">
        <form className="stack" style={{ gap: 22 }} onSubmit={submit}>
          <Field label="What's happening?" error={f.errors.title}>
            {(id) => (
              <Input id={id} big value={v.title} onChange={(e) => f.set("title", e.target.value)} placeholder="Outlook keeps asking for my password" autoFocus required minLength={3} />
            )}
          </Field>
          <Field label="More detail" hint="What you tried, error messages, when it started." error={f.errors.description}>
            {(id) => <Textarea id={id} rows={5} value={v.description} onChange={(e) => f.set("description", e.target.value)} />}
          </Field>

          {devices.data?.devices.length ? (
            <fieldset className="fieldset">
              <legend className="field__label">Which device?</legend>
              <div className="device-choices">
                {devices.data.devices.map(({ item }) => (
                  <Choice
                    key={item.id}
                    on={v.ci_id === item.id}
                    onClick={() => f.set("ci_id", v.ci_id === item.id ? 0 : item.id)}
                    label={item.name}
                    sub={[TYPE_LABEL[item.ci_type], item.tag].filter(Boolean).join(" · ")}
                  />
                ))}
                <Choice on={v.ci_id === 0} onClick={() => f.set("ci_id", 0)} label="Something else" sub="Or not sure" />
              </div>
            </fieldset>
          ) : null}

          <fieldset className="fieldset">
            <legend className="field__label">How much is it getting in the way?</legend>
            <div className="choices" role="radiogroup">
              {HOW_BAD.map((o) => (
                <Choice key={o.urgency} on={v.urgency === o.urgency} onClick={() => f.set("urgency", o.urgency)} label={o.label} sub={o.sub} />
              ))}
            </div>
          </fieldset>
          <fieldset className="fieldset">
            <legend className="field__label">Who else has this problem?</legend>
            <div className="choices choices--row" role="radiogroup">
              {WHO.map((o) => (
                <Choice key={o.impact} on={v.impact === o.impact} onClick={() => f.set("impact", o.impact)} label={o.label} />
              ))}
            </div>
          </fieldset>

          <div>
            <input
              ref={fileRef}
              type="file"
              multiple
              hidden
              onChange={(e) => {
                setFiles([...files, ...Array.from(e.target.files ?? [])]);
                e.target.value = "";
              }}
            />
            <div className="files">
              {files.map((file, i) => (
                <span key={i} className="file-chip">
                  <Paperclip size={13} /> <span className="file-chip__name">{file.name}</span>
                  <button type="button" className="file-chip__x" aria-label={`Remove ${file.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}>
                    <X size={11} />
                  </button>
                </span>
              ))}
              <Button type="button" variant="ghost" size="sm" onClick={() => fileRef.current?.click()}>
                <Paperclip size={14} /> Add a screenshot or file
              </Button>
            </div>
          </div>

          {f.formError ? <div className="field__error">{f.formError}</div> : null}
          <div className="row">
            <Button type="submit" variant="primary" size="lg" busy={busy} disabled={v.title.trim().length < 3}>
              Send to IT
            </Button>
          </div>
        </form>

        <aside className="deflect" aria-live="polite">
          {suggest.data?.length ? (
            <>
              <div className="deflect__label">These might fix it</div>
              {suggest.data.map((a) => (
                <Link key={a.id} to={`/kb/${a.id}`} target="_blank" className="deflect__item">
                  <BookOpenText size={16} />
                  <span>
                    <span className="deflect__title">{a.title}</span>
                    <span className="deflect__excerpt">{a.excerpt}</span>
                  </span>
                </Link>
              ))}
            </>
          ) : (
            <div className="deflect__empty">
              <CheckCircle size={18} />
              <span>As you type, answers from the knowledge base show up here. Sometimes the fix takes a minute.</span>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
