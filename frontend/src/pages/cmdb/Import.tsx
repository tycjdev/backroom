import { CheckCircle, FileCsv, UploadSimple, WarningCircle } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError } from "../../api/client";
import { Button, PageHead, useToast } from "../../ui";

interface Report {
  total: number;
  create: number;
  update: number;
  errors: { row: number; message: string }[];
  warnings: { row: number; message: string }[];
  columns: Record<string, string>;
  new_lookups: { models: string[]; locations: string[]; vendors: string[] };
  committed: boolean;
}

async function upload(file: File, commit: boolean): Promise<Report> {
  const body = new FormData();
  body.append("file", file);
  body.append("commit", commit ? "true" : "false");
  const csrf = document.cookie.split("; ").find((c) => c.startsWith("backroom_csrf="))?.split("=")[1] ?? "";
  const res = await fetch("/api/v1/imports/items", { method: "POST", body, headers: { "x-csrf-token": csrf } });
  const data = await res.json();
  if (!res.ok) throw new ApiError(data);
  return data;
}

const FIELD_LABEL: Record<string, string> = {
  tag: "Asset tag", name: "Name", serial: "Serial", hostname: "Hostname", type: "Type", manufacturer: "Manufacturer",
  model: "Model", status: "Status", location: "Location", assigned_to: "Assigned to", department: "Department",
  vendor: "Vendor", purchase_date: "Purchase date", purchase_cost: "Purchase cost", warranty_end: "Warranty end",
  warranty_months: "Warranty months", notes: "Notes",
};

export default function Import() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const check = useMutation({
    mutationFn: (f: File) => upload(f, false),
    onSuccess: setReport,
    onError: (e: Error) => setError(e.message),
  });
  const commit = useMutation({
    mutationFn: () => upload(file!, true),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["items"] });
      toast(`Imported ${r.create} new and updated ${r.update} devices`);
      nav("/devices");
    },
    onError: (e: Error) => setError(e.message),
  });
  const pick = (f: File | undefined) => {
    if (!f) return;
    setFile(f);
    setReport(null);
    setError(null);
    check.mutate(f);
  };
  const lookups = report ? Object.entries(report.new_lookups).filter(([, v]) => v.length) : [];
  return (
    <div className="page page--narrow">
      <PageHead
        eyebrow={<Link to="/devices">Devices</Link>}
        title="Import devices"
        sub="Upload a CSV. Backroom reads its own columns and a Snipe-IT asset export, checks every row, and changes nothing until you confirm."
      />
      <label
        className={`drop ${check.isPending ? "is-busy" : ""}`}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          pick(e.dataTransfer.files[0]);
        }}
      >
        <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={(e) => pick(e.target.files?.[0])} />
        <FileCsv size={30} />
        {file ? <strong>{file.name}</strong> : <strong>Drop a CSV here, or choose a file</strong>}
        <span className="muted">Up to 5,000 rows. Existing devices are matched by asset tag, then serial.</span>
        <Button size="sm" onClick={() => input.current?.click()}>
          <UploadSimple size={14} /> Choose file
        </Button>
      </label>
      {error ? (
        <p className="field__error" style={{ marginTop: 12 }}>
          {error}
        </p>
      ) : null}
      {report ? (
        <section className="panel" style={{ marginTop: 16 }}>
          <div className="panel__head">
            {report.errors.length ? <WarningCircle size={20} color="var(--red)" /> : <CheckCircle size={20} color="var(--green)" />}
            <h2 style={{ flex: 1 }}>
              {report.errors.length
                ? `${report.errors.length} ${report.errors.length === 1 ? "row needs" : "rows need"} fixing`
                : `Ready: ${report.create} new, ${report.update} updated`}
            </h2>
            <Button variant="primary" disabled={report.errors.length > 0 || report.total === 0} busy={commit.isPending} onClick={() => commit.mutate()}>
              Import {report.create + report.update} devices
            </Button>
          </div>
          <div className="panel__body stack">
            <div>
              <div className="side-card__label">Columns found</div>
              <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
                {Object.entries(report.columns).map(([k, v]) => (
                  <span key={k} className="badge badge--outline">
                    {v} → {FIELD_LABEL[k] ?? k}
                  </span>
                ))}
              </div>
            </div>
            {lookups.length ? (
              <div>
                <div className="side-card__label">Will also add</div>
                {lookups.map(([k, v]) => (
                  <div key={k}>
                    <span className="muted">{k[0].toUpperCase() + k.slice(1)}:</span> {v.join(", ")}
                  </div>
                ))}
              </div>
            ) : null}
            {report.errors.length || report.warnings.length ? (
              <div className="table-wrap"><table className="table">
                <thead>
                  <tr>
                    <th className="t-shrink">Row</th>
                    <th>Problem</th>
                  </tr>
                </thead>
                <tbody>
                  {report.errors.map((e, i) => (
                    <tr key={`e${i}`}>
                      <td className="num">{e.row}</td>
                      <td style={{ color: "var(--red)" }}>{e.message}</td>
                    </tr>
                  ))}
                  {report.warnings.map((e, i) => (
                    <tr key={`w${i}`}>
                      <td className="num">{e.row}</td>
                      <td style={{ color: "var(--amber)" }}>{e.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            ) : null}
          </div>
        </section>
      ) : null}
    </div>
  );
}
