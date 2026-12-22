import { AppleLogo, Cpu, WifiHigh, HardDrive, LinuxLogo, Memory, Package, ShieldCheck, User, WindowsLogo } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { get, type Schemas } from "../../api/client";
import { ago, date } from "../../lib/format";
import { Empty, Input, Tip } from "../../ui";

type Facts = {
  os?: { family?: string; name?: string; version?: string; build?: string };
  hardware?: { manufacturer?: string; model?: string; cpu?: string; cores?: number; memory_mb?: number; disks?: { mount: string; size_gb: number; free_gb: number }[] };
  network?: { name: string; mac?: string; ipv4: string[] }[];
  last_user?: string | null;
  uptime_seconds?: number | null;
  agent_version?: string;
};

function osIcon(f?: string) {
  return f === "windows" ? <WindowsLogo size={16} /> : f === "darwin" ? <AppleLogo size={16} /> : <LinuxLogo size={16} />;
}

function uptime(s?: number | null) {
  if (!s) return null;
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  return d ? `${d}d ${h}h` : `${h}h`;
}

/** What the agent last reported about this computer. */
export function AgentFacts({ facts, lastSeen }: { facts: Facts; lastSeen: string | null | undefined }) {
  if (!lastSeen || !facts?.os) return null;
  const hw = facts.hardware ?? {};
  const mem = hw.memory_mb ? `${Math.round(hw.memory_mb / 1024)} GB` : null;
  return (
    <section className="panel facts-card">
      <div className="panel__head">
        <h2>From the agent</h2>
        <span className="row muted" style={{ fontSize: "var(--text-sm)", gap: 6 }}>
          <ShieldCheck size={14} /> Reported {ago(lastSeen)}
        </span>
      </div>
      <div className="facts-grid">
        <div className="fact">
          {osIcon(facts.os.family)}
          <span>
            <span className="fact__label">System</span>
            <span className="fact__value">
              {facts.os.name} {facts.os.version}
            </span>
          </span>
        </div>
        {hw.cpu ? (
          <div className="fact">
            <Cpu size={16} />
            <span>
              <span className="fact__label">Processor</span>
              <span className="fact__value">
                {hw.cpu}
                {hw.cores ? <span className="faint"> · {hw.cores} threads</span> : null}
              </span>
            </span>
          </div>
        ) : null}
        {mem ? (
          <div className="fact">
            <Memory size={16} />
            <span>
              <span className="fact__label">Memory</span>
              <span className="fact__value">{mem}</span>
            </span>
          </div>
        ) : null}
        {facts.last_user ? (
          <div className="fact">
            <User size={16} />
            <span>
              <span className="fact__label">Last signed in</span>
              <span className="fact__value mono">{facts.last_user}</span>
            </span>
          </div>
        ) : null}
        {hw.disks?.map((d) => {
          const used = d.size_gb ? Math.round(((d.size_gb - d.free_gb) / d.size_gb) * 100) : 0;
          return (
            <div key={d.mount} className="fact fact--wide">
              <HardDrive size={16} />
              <span style={{ flex: 1 }}>
                <span className="fact__label">
                  {d.mount === "/" ? "Disk" : `Drive ${d.mount}`}, {Math.round(d.free_gb)} GB free of {Math.round(d.size_gb)} GB
                </span>
                <span className={`disk ${used >= 90 ? "disk--full" : used >= 75 ? "disk--tight" : ""}`} aria-label={`${used}% used`}>
                  <span style={{ width: `${used}%` }} />
                </span>
              </span>
            </div>
          );
        })}
        {facts.network?.length ? (
          <div className="fact fact--wide">
            <WifiHigh size={16} />
            <span>
              <span className="fact__label">Network</span>
              <span className="fact__value mono" style={{ fontSize: "var(--text-sm)" }}>
                {facts.network.map((n) => `${n.name} ${n.ipv4.join(", ")}`).join("   ")}
              </span>
            </span>
          </div>
        ) : null}
      </div>
      <div className="facts-foot faint">
        Agent {facts.agent_version}
        {uptime(facts.uptime_seconds) ? ` · up ${uptime(facts.uptime_seconds)}` : ""}
      </div>
    </section>
  );
}

export function SoftwareTab({ itemId }: { itemId: number }) {
  const q = useQuery({ queryKey: ["item-software", itemId], queryFn: () => get<Schemas["ItemSoftware"][]>(`/items/${itemId}/software`) });
  const [filter, setFilter] = useState("");
  if (!q.data) return <div className="skeleton" style={{ height: 120 }} />;
  if (!q.data.length)
    return (
      <section className="panel">
        <Empty icon={<Package size={22} />} title="No software reported">
          Install the agent on this computer to see what's on it.
        </Empty>
      </section>
    );
  const shown = q.data.filter((s) => !filter || s.name.toLowerCase().includes(filter.toLowerCase()) || (s.publisher ?? "").toLowerCase().includes(filter.toLowerCase()));
  return (
    <section className="panel">
      <div className="toolbar">
        <Input placeholder="Filter" value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: 220, height: 30 }} aria-label="Filter software" />
        <div className="spacer" />
        <span className="muted num">{q.data.length} apps</span>
      </div>
      <div className="table-wrap"><table className="table">
        <thead>
          <tr>
            <th>App</th>
            <th>Version</th>
            <th>Publisher</th>
            <th style={{ textAlign: "right" }}>First seen</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((s) => (
            <tr key={`${s.name}-${s.version}`}>
              <td style={{ fontWeight: 500 }}>{s.name}</td>
              <td className="mono muted" style={{ fontSize: "var(--text-sm)" }}>
                {s.version}
              </td>
              <td className="muted">{s.publisher}</td>
              <td className="muted" style={{ textAlign: "right" }}>
                <Tip label={date(s.first_seen_at)}>
                  <span>{ago(s.first_seen_at)}</span>
                </Tip>
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </section>
  );
}
