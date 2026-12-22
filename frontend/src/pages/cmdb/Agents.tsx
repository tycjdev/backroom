import { AppleLogo, Copy, Key, LinuxLogo, Plus, ShieldCheck, Trash, WindowsLogo } from "@phosphor-icons/react";
import * as Tabs from "@radix-ui/react-tabs";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { del, get, post, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { ago, date } from "../../lib/format";
import { Badge, Button, Dialog, Empty, ErrorNote, Field, Input, PageHead, Select, SkeletonRows, Tip, useToast } from "../../ui";

type AgentRow = Schemas["AgentOut"];
type Token = Schemas["TokenOut"];

const OS_LABEL: Record<string, string> = { windows: "Windows", darwin: "macOS", linux: "Linux" };

function CopyBlock({ text }: { text: string }) {
  const toast = useToast();
  return (
    <div className="code">
      <pre>{text}</pre>
      <button
        className="code__copy"
        aria-label="Copy"
        onClick={() => {
          void navigator.clipboard?.writeText(text);
          toast("Copied");
        }}
      >
        <Copy size={14} />
      </button>
    </div>
  );
}

function Install({ token }: { token: string }) {
  const server = window.location.origin;
  return (
    <Tabs.Root defaultValue="windows">
      <Tabs.List className="tabs__list" style={{ marginBottom: 12 }}>
        <Tabs.Trigger className="tabs__trigger" value="windows">
          <WindowsLogo size={14} style={{ verticalAlign: -2, marginRight: 6 }} />
          Windows
        </Tabs.Trigger>
        <Tabs.Trigger className="tabs__trigger" value="macos">
          <AppleLogo size={14} style={{ verticalAlign: -2, marginRight: 6 }} />
          macOS
        </Tabs.Trigger>
        <Tabs.Trigger className="tabs__trigger" value="linux">
          <LinuxLogo size={14} style={{ verticalAlign: -2, marginRight: 6 }} />
          Linux
        </Tabs.Trigger>
      </Tabs.List>
      <Tabs.Content value="windows">
        <p className="muted install-note">In PowerShell as administrator. It installs to Program Files and runs as a scheduled task under SYSTEM.</p>
        <CopyBlock text={`& ([scriptblock]::Create((iwr ${server}/api/v1/agent/downloads/install-windows.ps1 -UseBasicParsing))) -Server ${server} -Token ${token}`} />
      </Tabs.Content>
      <Tabs.Content value="macos">
        <p className="muted install-note">In Terminal. It installs a launch daemon. The build isn't notarised yet, so the script clears the download flag on the agent itself.</p>
        <CopyBlock text={`curl -fsSL ${server}/api/v1/agent/downloads/install-macos.sh | sudo sh -s -- --server ${server} --token ${token}`} />
      </Tabs.Content>
      <Tabs.Content value="linux">
        <p className="muted install-note">Any distribution with systemd. The service is locked down to read-only.</p>
        <CopyBlock text={`curl -fsSL ${server}/api/v1/agent/downloads/install-linux.sh | sudo sh -s -- --server ${server} --token ${token}`} />
      </Tabs.Content>
    </Tabs.Root>
  );
}

function NewToken({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [days, setDays] = useState("30");
  const [created, setCreated] = useState<Schemas["TokenCreated"] | null>(null);
  const m = useMutation({
    mutationFn: () => post<Schemas["TokenCreated"]>("/agent-tokens", { name, expires_in_days: days ? Number(days) : null }),
    onSuccess: (t) => {
      setCreated(t);
      qc.invalidateQueries({ queryKey: ["agent-tokens"] });
    },
  });
  const close = (v: boolean) => {
    if (!v) {
      setCreated(null);
      setName("");
    }
    onOpenChange(v);
  };
  return (
    <Dialog
      open={open}
      onOpenChange={close}
      wide
      title={created ? `Install with "${created.name}"` : "Create an enrolment token"}
      description={
        created
          ? "Copy the command for each kind of computer. The token is shown only now; if you lose it, create another."
          : "Computers use the token once, to swap it for their own key. Make one per rollout so you can revoke it on its own."
      }
      footer={
        created ? (
          <Button variant="primary" onClick={() => close(false)}>
            Done
          </Button>
        ) : (
          <>
            <Button variant="ghost" onClick={() => close(false)}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => m.mutate()} busy={m.isPending} disabled={!name.trim()}>
              Create token
            </Button>
          </>
        )
      }
    >
      {created ? (
        <div className="stack" style={{ gap: 14 }}>
          <CopyBlock text={created.token} />
          <Install token={created.token} />
        </div>
      ) : (
        <div className="form-grid">
          <Field label="Name">{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} placeholder="Makati laptops, January" autoFocus />}</Field>
          <Field label="Stops working after">
            {(id) => (
              <Select id={id} value={days} onChange={(e) => setDays(e.target.value)}>
                <option value="7">7 days</option>
                <option value="30">30 days</option>
                <option value="90">90 days</option>
                <option value="">Never</option>
              </Select>
            )}
          </Field>
        </div>
      )}
    </Dialog>
  );
}

export default function Agents() {
  const qc = useQueryClient();
  const toast = useToast();
  const { can } = useSession();
  const [state, setState] = useState("all");
  const [creating, setCreating] = useState(false);
  const summary = useQuery({ queryKey: ["agents", "summary"], queryFn: () => get<{ agents: number; stale: number; by_os: Record<string, number>; computers: number }>("/agents/summary") });
  const list = useQuery({ queryKey: ["agents", state], queryFn: () => get<Page<AgentRow>>("/agents", { state, limit: 200 }), placeholderData: keepPreviousData });
  const tokens = useQuery({ queryKey: ["agent-tokens"], queryFn: () => get<Token[]>("/agent-tokens"), enabled: can("admin") });
  const revoke = useMutation({
    mutationFn: (id: number) => del(`/agent-tokens/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["agent-tokens"] }),
    onError: (e) => toast(e instanceof Error ? e.message : "Couldn't revoke it.", "error"),
  });
  const s = summary.data;
  const coverage = s && s.computers ? Math.round((Math.min(s.agents, s.computers) / s.computers) * 100) : 0;
  return (
    <div className="page">
      <PageHead
        title="Agents"
        sub="The read-only agent reports each computer's hardware and installed software once a day. It can't run commands."
        actions={
          can("admin") ? (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus size={15} weight="bold" /> Install on computers
            </Button>
          ) : null
        }
      />
      <div className="stats">
        <div className="stat">
          <div className="stat__label">Reporting</div>
          <div className="stat__value num">{s ? s.agents - s.stale : "–"}</div>
          <div className="stat__note">{s ? `of ${s.agents} agents` : ""}</div>
        </div>
        <div className={`stat ${s?.stale ? "is-hot" : ""}`}>
          <div className="stat__label">Quiet for 3 days or more</div>
          <div className="stat__value num">{s?.stale ?? "–"}</div>
          <div className="stat__note">Off, retired or uninstalled</div>
        </div>
        <div className="stat">
          <div className="stat__label">Computers covered</div>
          <div className="stat__value num">
            {s ? `${coverage}%` : "–"}
          </div>
          <div className="coverage" aria-hidden>
            <span style={{ width: `${coverage}%` }} />
          </div>
        </div>
        <div className="stat">
          <div className="stat__label">By system</div>
          <div className="os-split">
            {Object.entries(s?.by_os ?? {}).map(([os, n]) => (
              <span key={os}>
                {os === "windows" ? <WindowsLogo size={14} /> : os === "darwin" ? <AppleLogo size={14} /> : <LinuxLogo size={14} />} {n}
              </span>
            ))}
            {s && !Object.keys(s.by_os).length ? <span className="faint">None yet</span> : null}
          </div>
        </div>
      </div>

      <section className="panel">
        <div className="toolbar">
          <div className="segmented">
            <button className={state === "all" ? "is-on" : ""} onClick={() => setState("all")}>
              All
            </button>
            <button className={state === "stale" ? "is-on" : ""} onClick={() => setState("stale")}>
              Quiet
            </button>
          </div>
          <div className="spacer" />
          <span className="row muted" style={{ fontSize: "var(--text-sm)", gap: 6 }}>
            <ShieldCheck size={15} /> Read-only. Sends inventory over HTTPS with its own key.
          </span>
        </div>
        {list.error ? <ErrorNote error={list.error} /> : null}
        {list.data && !list.data.items.length ? (
          <Empty icon={<ShieldCheck size={22} />} title={state === "stale" ? "Every agent reported recently" : "No agents yet"}>
            {state === "stale" ? "Nice." : "Create a token and run one command on each computer. Most rollouts push it with Intune, Jamf or a login script."}
          </Empty>
        ) : (
          <div className="table-wrap"><table className="table">
            <thead>
              <tr>
                <th>Computer</th>
                <th>System</th>
                <th>Agent</th>
                <th>Last report</th>
                <th>Enrolled</th>
              </tr>
            </thead>
            {list.isLoading ? (
              <SkeletonRows cols={5} />
            ) : (
              <tbody>
                {list.data?.items.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <Link to={`/items/${a.ci.id}`} style={{ fontWeight: 500 }}>
                        {a.ci.name}
                      </Link>
                      <div className="faint mono" style={{ fontSize: "var(--text-sm)" }}>
                        {a.hostname}
                        {a.ci.tag && a.ci.tag.toLowerCase() !== a.hostname.toLowerCase() ? ` · ${a.ci.tag}` : ""}
                      </div>
                    </td>
                    <td className="muted">{OS_LABEL[a.os_family] ?? a.os_family}</td>
                    <td className="mono muted" style={{ fontSize: "var(--text-sm)" }}>
                      {a.agent_version}
                    </td>
                    <td>
                      {a.stale ? (
                        <Badge tone="amber" dot>
                          {a.last_report_at ? ago(a.last_report_at) : "Never"}
                        </Badge>
                      ) : (
                        <span className="row" style={{ gap: 6 }}>
                          <span className="live-dot" />
                          {ago(a.last_report_at)}
                        </span>
                      )}
                    </td>
                    <td className="muted">{date(a.enrolled_at)}</td>
                  </tr>
                ))}
              </tbody>
            )}
          </table></div>
        )}
      </section>

      {can("admin") ? (
        <section className="panel" style={{ marginTop: 16 }}>
          <div className="panel__head">
            <h2>Enrolment tokens</h2>
          </div>
          {tokens.data?.length ? (
            <div className="table-wrap"><table className="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Token</th>
                  <th>Used</th>
                  <th>Stops working</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {tokens.data.map((t) => {
                  const dead = t.revoked_at || (t.expires_at && new Date(t.expires_at) < new Date());
                  return (
                    <tr key={t.id} className={dead ? "is-dead" : ""}>
                      <td style={{ fontWeight: 500 }}>
                        <Key size={13} className="faint" style={{ verticalAlign: -1, marginRight: 6 }} />
                        {t.name}
                      </td>
                      <td className="mono muted">{t.prefix}…</td>
                      <td className="num">
                        {t.uses}
                        {t.max_uses ? ` of ${t.max_uses}` : ""}
                      </td>
                      <td className="muted">{t.revoked_at ? "Revoked" : t.expires_at ? date(t.expires_at) : "Never"}</td>
                      <td style={{ textAlign: "right" }}>
                        {!t.revoked_at ? (
                          <Tip label="Revoke. Computers already enrolled keep working.">
                            <Button size="sm" variant="ghost" icon aria-label={`Revoke ${t.name}`} onClick={() => revoke.mutate(t.id)}>
                              <Trash size={13} />
                            </Button>
                          </Tip>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table></div>
          ) : (
            <div className="panel__body muted">No tokens yet. Create one to start installing.</div>
          )}
        </section>
      ) : null}
      <NewToken open={creating} onOpenChange={setCreating} />
    </div>
  );
}
