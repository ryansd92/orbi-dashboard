import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowDown,
  ArrowUp,
  Cable,
  Check,
  CheckCheck,
  ChevronRight,
  Clock3,
  Database,
  FileClock,
  Globe2,
  HelpCircle,
  LayoutDashboard,
  ListFilter,
  Monitor,
  Moon,
  Network,
  Orbit,
  Radio,
  RefreshCw,
  Router,
  Search,
  Server,
  Settings2,
  ShieldCheck,
  Sun,
  Wifi,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import "./styles.css";
import { FirmwareView } from "./FirmwareView";
import type { FirmwareStatus } from "./FirmwareView";

type RecordData = Record<string, unknown>;
type Observation<T = RecordData> = {
  id: number;
  at: number;
  kind: string;
  source: string;
  firmware: string | null;
  data: T;
  demo: number;
};
type Finding = {
  id: number;
  at: number;
  kind: string;
  title: string;
  detail: string;
  observation_id: number;
  previous_observation_id: number | null;
};
type Device = {
  mac: string;
  name: string;
  nickname: string | null;
  device_model: string | null;
  device_type: string | null;
  device_brand: string | null;
  name_user_set: number | null;
  model_user_set: number | null;
  type_user_set: number | null;
  details_observed_at: number | null;
  details_observation_id: number | null;
  ip: string | null;
  connection: string | null;
  link_rate_mbps: number | null;
  first_seen: number;
  last_seen: number;
  present: number;
  locally_administered_mac: number;
};
type Capability = {
  name: string;
  state: string;
  detail: string;
  checked_at: number | null;
  observation_id: number | null;
  enabled: boolean;
};
type Run = {
  id: number;
  started_at: number;
  finished_at: number | null;
  group_name: string;
  status: string;
  error: string | null;
  duration_ms: number | null;
  observation_id: number | null;
};
type Health = {
  telegram?: {
    enabled: boolean;
    counts: Record<string, number>;
    delivery: { at: number; error: string | null } | null;
    next_attempt_at: number;
  };
  capabilities: Capability[];
  runs: Run[];
  latest_runs: Run[];
  intervals: Record<string, number>;
  retention_days: number;
  tls_mode: string;
  router_timezone: string;
  mode: string;
};
type Overview = {
  internet?: { enabled: boolean; interval: number; state: string; stale: boolean; observation: Observation | null };
  mode: string;
  now: number;
  router_address: string;
  expected_model: string;
  expected_firmware: string;
  snapshots: Record<string, Observation | null>;
  device_count: number | null;
  stale: Record<string, boolean>;
  findings: Finding[];
};
type Counter = {
  rx_rate: { bps: number | null; reason: string };
  tx_rate: { bps: number | null; reason: string };
};
type Usage = {
  samples: Observation<Counter>[];
  meter: Observation<{
    totals: Record<string, number | null>;
    unit: string;
  }> | null;
  capability: Capability;
  stale: boolean;
};
type DeviceList = {
  items: Device[];
  observation: Observation | null;
  stale: boolean;
};
type Satellite = {
  mac: string; name: string | null; ip: string | null; model: string | null;
  firmware: string | null; connection: string | null; parent_mac: string | null;
  hops: number | null; backhaul_status: string | null; backhaul_status_code: string | null;
  signal_value: number | null; signal_unit: string | null;
  first_seen: number; last_seen: number; present: number; observation_id: number | null;
};
type SatelliteList = {
  items: Satellite[]; observation: Observation | null; stale: boolean;
  enabled: boolean; capability: Capability;
};
type SatelliteHistory = { satellite: Satellite; connection_history: DeviceHistory["connection_history"] };
type MeshClient = { mac: string; name: string | null; nickname: string | null; ip: string | null; connection: string | null; connected_orbi_mac: string | null };
type Association = { node_id: string | null; node_name: string | null; node_kind: string | null; node_mac: string | null; state: "reported" | "unknown" | "stale"; observation_id: number; observed_at: number; identity_observation_id: number | null };
type MeshNode = { id: string; kind: string; name: string; mac: string | null; stale: boolean; count: number | null; devices: MeshClient[] };
type Topology = { nodes: MeshNode[]; unassigned: MeshClient[]; associations: Record<string, Association>; observation_id: number | null; observed_at: number | null; stale: boolean; complete: boolean };
type Event = {
  id: number;
  observed_at: number;
  event_at: string | null;
  time_quality: string;
  kind: string;
  message: string;
  observation_id: number;
  interpretation?: { title: string; explanation: string; mac: string | null; ip: string | null; router_time: string | null };
  device?: { mac: string; name: string; nickname: string | null } | null;
  change?: { previous_ip: string; ip: string };
};
type Events = {
  items: Event[];
  total: number;
  snapshot: Observation | null;
  stale: boolean;
  storage: "encrypted" | "simulated";
  search_truncated: boolean;
  device_mac?: string | null;
  retention_policy?: string | null;
  summary: { kind: string; count: number }[];
  hourly: { at: number; kind: string; count: number }[];
};
type Configuration = {
  snapshot: Observation | null;
  changes: Finding[];
  stale: boolean;
};
type DeviceHistory = {
  device: Device;
  connection_history: {
    start: number; end: number; arrivals: number; departures: number;
    sample_count: number; truncated: boolean; gap_after_seconds: number;
    segments: { state: "listed" | "not_listed" | "unknown"; start: number; end: number; observation_id: number | null; last_observation_id: number | null }[];
    changes: { kind: "first_seen" | "baseline" | "resumed" | "appeared" | "disappeared"; at: number; listed: boolean; observation_id: number; previous_observation_id: number | null; previous_at: number | null; source: string }[];
  };
  samples: {
    id: number;
    at: number;
    source: string;
    device: RecordData | null;
  }[];
};
const navigation: { name: string; icon: LucideIcon; description: string }[] = [
  {
    name: "Overview",
    icon: LayoutDashboard,
    description: "A quieter way to keep an eye on your network.",
  },
  {
    name: "Devices",
    icon: Monitor,
    description: "Know what connects. Remember what changes.",
  },
  {
    name: "Satellites",
    icon: Radio,
    description: "The connections that carry your network further.",
  },
  {
    name: "Events",
    icon: FileClock,
    description: "Your router’s observations, with the context they deserve.",
  },
  {
    name: "Configuration",
    icon: Settings2,
    description: "Small changes, a clear history.",
  },
  {
    name: "Usage",
    icon: Activity,
    description: "Traffic you can measure. Limits you can see.",
  },
  {
    name: "Firmware",
    icon: ShieldCheck,
    description: "Know what’s installed. Know what’s still supported.",
  },
  {
    name: "Collector",
    icon: Database,
    description: "Every source, every limitation, out in the open.",
  },
];
async function api<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api" + path, { signal });
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
}
function relative(at: number | null | undefined) {
  if (!at) return "Never observed";
  const seconds = Math.max(0, Date.now() / 1000 - at);
  return seconds < 60
    ? "Just now"
    : seconds < 3600
      ? `${Math.floor(seconds / 60)}m ago`
      : seconds < 86400
        ? `${Math.floor(seconds / 3600)}h ago`
        : `${Math.floor(seconds / 86400)}d ago`;
}
const date = (at: number) =>
  new Date(at * 1000).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
const fullDate = (at: number) => new Date(at * 1000).toLocaleString();
const known = (value: unknown) =>
  value === null || value === undefined ? "Unknown" : String(value);
const label = (value: string) => value.replaceAll("_", " ");
const eventLabel = (value: string) => ({ dhcp_ip_changed: "IP address changes", dhcp_lease: "Address leases (legacy)", admin_connection: "Router access", internet_connected: "Internet available", disconnect: "Disconnections", router_security_label: "Router warnings", port_mapping: "Port activity", router: "Other events" }[value] || label(value));
const uptime = (seconds: unknown) =>
  typeof seconds !== "number"
    ? "Unknown"
    : `${Math.floor(seconds / 86400)}d ${Math.floor((seconds % 86400) / 3600)}h`;
const rate = (bps: number | null | undefined) =>
  bps == null ? "—" : (bps / 1e6).toFixed(1);

function connectionLabel(value: string | null) {
  const raw = value?.trim();
  if (!raw || /^(unknown|--|<unknown>)$/i.test(raw)) return "Connection unknown";
  if (/^(wired|ethernet)$/i.test(raw)) return "Wired";
  const band = raw.match(/^(2\.4|5(?:\.0)?|6)\s*GHz$/i);
  if (band) return `Wi-Fi · ${Number(band[1])} GHz`;
  if (/^(wireless|wi-?fi)$/i.test(raw)) return "Wi-Fi · band unknown";
  return raw;
}

function ConnectionTag({ value }: { value: string | null }) {
  const text = connectionLabel(value);
  const Icon = text === "Wired" ? Cable : text.startsWith("Wi-Fi") ? Wifi : HelpCircle;
  return <span className="connection-tag" title="Connection reported by Orbi at the last device observation"><Icon size={13} aria-hidden="true" />{text}</span>;
}

function Badge({
  children,
  tone = "",
}: {
  children: React.ReactNode;
  tone?: string;
}) {
  return <span className={`badge ${tone}`}>{children}</span>;
}
function Empty({
  icon: Icon = HelpCircle,
  title,
  children,
}: {
  icon?: LucideIcon;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="empty">
      <Icon size={30} strokeWidth={1.3} />
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
function Panel({
  title,
  eyebrow,
  action,
  children,
  className = "",
}: {
  title: string;
  eyebrow?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-header">
        <div>
          {eyebrow && <span className="eyebrow">{eyebrow}</span>}
          <h2>{title}</h2>
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}
function EvidenceButton({
  id,
  onOpen,
  children = "View observation",
}: {
  id: number | null;
  onOpen: (id: number) => void;
  children?: React.ReactNode;
}) {
  return id ? (
    <button className="text-button" onClick={() => onOpen(id)}>
      {children}
      <ChevronRight size={15} />
    </button>
  ) : null;
}
function Findings({
  items,
  onOpen,
}: {
  items: Finding[];
  onOpen: (id: number) => void;
}) {
  if (!items.length)
    return (
      <Empty icon={ShieldCheck} title="A clean starting point">
        Findings appear when collected observations show a meaningful change.
      </Empty>
    );
  return (
    <div className="findings">
      {items.map((f) => (
        <article className="finding" key={f.id}>
          <span
            className={`finding-icon ${f.kind === "router_event" ? "amber" : ""}`}
          >
            {f.kind === "new_device" ? (
              <Monitor size={18} />
            ) : f.kind === "configuration" ? (
              <Settings2 size={18} />
            ) : (
              <Activity size={18} />
            )}
          </span>
          <div className="finding-copy">
            <div className="row">
              <h3>{f.title}</h3>
              <time title={fullDate(f.at)}>{relative(f.at)}</time>
            </div>
            <p>
              {f.kind === "configuration"
                ? "A selected value changed between snapshots. Inspect the before and after below."
                : f.detail}
            </p>
            <div className="row start">
              <EvidenceButton id={f.observation_id} onOpen={onOpen} />
              {f.previous_observation_id && (
                <EvidenceButton id={f.previous_observation_id} onOpen={onOpen}>
                  Previous observation
                </EvidenceButton>
              )}
            </div>
          </div>
        </article>
      ))}
    </div>
  );
}

function UsageChart({
  usage,
  hours,
  setHours,
  compact = false,
}: {
  usage: Usage | null;
  hours: number;
  setHours: (n: number) => void;
  compact?: boolean;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const samples = usage?.samples || [];
  const valid = samples.filter(
    (s) => s.data.rx_rate.bps != null || s.data.tx_rate.bps != null,
  );
  const current = hover === null ? samples.at(-1) : samples[hover];
  const maximum =
    Math.max(
      10e6,
      ...samples.flatMap((s) => [
        s.data.rx_rate.bps || 0,
        s.data.tx_rate.bps || 0,
      ]),
    ) * 1.2;
  const start = samples[0]?.at || 0,
    end = samples.at(-1)?.at || 1;
  const x = (at: number) =>
    54 + ((at - start) / Math.max(1, end - start)) * 820;
  const y = (bps: number) => 180 - (bps / maximum) * 150;
  const paths = (direction: "rx_rate" | "tx_rate") => {
    const segments: string[] = [];
    let segment = "";
    let prev = 0;
    samples.forEach((s) => {
      const bps = s.data[direction].bps;
      if (bps == null || (prev && s.at - prev > 360)) {
        if (segment) segments.push(segment);
        segment = "";
      }
      if (bps != null) segment += `${segment ? " L" : "M"}${x(s.at)},${y(bps)}`;
      prev = s.at;
    });
    if (segment) segments.push(segment);
    return segments;
  };
  return (
    <Panel
      title="Internet throughput"
      eyebrow="NETWORK ACTIVITY"
      action={
        <div className="segmented" aria-label="Chart period">
          {[4, 24, 168].map((n) => (
            <button
              key={n}
              className={hours === n ? "selected" : ""}
              onClick={() => {
                setHover(null);
                setHours(n);
              }}
            >
              {n === 168 ? "7d" : `${n}h`}
            </button>
          ))}
        </div>
      }
    >
      {!valid.length ? (
        <Empty icon={Activity} title="Waiting for trustworthy counters">
          Throughput requires validated cumulative WAN byte counters. Wi-Fi link
          speeds and Traffic Meter totals cannot substitute for them.
        </Empty>
      ) : (
        <>
          <div className="chart-metrics">
            <div>
              <span className="metric-label">
                <ArrowDown size={15} /> Download
              </span>
              <strong>
                {rate(current?.data.rx_rate.bps)}
                <small>Mbps</small>
              </strong>
            </div>
            <div>
              <span className="metric-label upload">
                <ArrowUp size={15} /> Upload
              </span>
              <strong>
                {rate(current?.data.tx_rate.bps)}
                <small>Mbps</small>
              </strong>
            </div>
            <div className="chart-time">
              <Badge tone="neutral">
                {current?.demo ? "Synthetic counters" : "WAN byte counters"}
              </Badge>
              {current && Date.now() / 1000 - current.at > 300 && (
                <Badge tone="warning">Stale sample</Badge>
              )}
              <span>{current ? date(current.at) : ""}</span>
            </div>
          </div>
          <div className="chart-wrap">
            <svg
              role="img"
              aria-label="Aggregate download and upload throughput over time, in megabits per second"
              viewBox="0 0 900 222"
              onMouseLeave={() => setHover(null)}
              onMouseMove={(event) => {
                const bounds = event.currentTarget.getBoundingClientRect();
                const pos =
                  ((event.clientX - bounds.left) / bounds.width) * 900;
                const at = start + ((pos - 54) / 820) * (end - start);
                let nearest = 0;
                samples.forEach((s, i) => {
                  if (Math.abs(s.at - at) < Math.abs(samples[nearest].at - at))
                    nearest = i;
                });
                setHover(nearest);
              }}
            >
              {[0, 1, 2, 3].map((n) => (
                <g key={n}>
                  <line
                    x1="54"
                    y1={30 + n * 50}
                    x2="874"
                    y2={30 + n * 50}
                    className="gridline"
                  />
                  <text x="42" y={35 + n * 50} textAnchor="end">
                    {Math.round((maximum / 1e6) * (1 - n / 3))}
                  </text>
                </g>
              ))}
              {paths("rx_rate").map((p, i) => (
                <path key={`rx${i}`} d={p} className="download-line" />
              ))}
              {paths("tx_rate").map((p, i) => (
                <path key={`tx${i}`} d={p} className="upload-line" />
              ))}
              {[0, 0.25, 0.5, 0.75, 1].map((n) => (
                <text
                  key={n}
                  x={54 + n * 820}
                  y="210"
                  textAnchor={n === 0 ? "start" : n === 1 ? "end" : "middle"}
                >
                  {new Date(
                    (start + (end - start) * n) * 1000,
                  ).toLocaleTimeString([], {
                    hour: "numeric",
                    minute: "2-digit",
                  })}
                </text>
              ))}
              {hover !== null && current && (
                <line
                  x1={x(current.at)}
                  y1="25"
                  x2={x(current.at)}
                  y2="180"
                  className="hoverline"
                />
              )}
            </svg>
          </div>
          <div className="chart-foot">
            <span>
              <span className="legend-dot" />
              Download <span className="legend-dot upload-dot" />
              Upload
            </span>
            <span>
              {compact
                ? "Gaps remain unknown"
                : "Rates use counter deltas / elapsed time · gaps remain unknown"}
            </span>
          </div>
        </>
      )}
    </Panel>
  );
}

function NicknameEditor({
  device,
  onSaved,
}: {
  device: Device;
  onSaved: (device: Device) => void;
}) {
  const [value, setValue] = useState(device.nickname || "");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  async function save(nickname: string) {
    setSaving(true);
    setMessage("");
    setFailed(false);
    try {
      const response = await fetch(
        `/api/devices/${encodeURIComponent(device.mac)}/nickname`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json", "X-Orbi-Local": "1" },
          body: JSON.stringify({ nickname }),
        },
      );
      if (!response.ok) throw new Error("save_failed");
      const updated: Device = await response.json();
      setValue(updated.nickname || "");
      onSaved(updated);
      setMessage(
        updated.nickname
          ? "Nickname saved locally."
          : "Nickname removed. Using the router name.",
      );
    } catch {
      setFailed(true);
      setMessage(
        "Couldn’t save the nickname. Your changes are still here; try again.",
      );
    } finally {
      setSaving(false);
    }
  }
  return (
    <form
      className="nickname-editor"
      onSubmit={(event) => {
        event.preventDefault();
        void save(value);
      }}
    >
      <label htmlFor="device-nickname">Local nickname</label>
      <p id="nickname-help">
        Your label stays with this MAC address even if the router name changes.
      </p>
      <input
        id="device-nickname"
        value={value}
        onChange={(event) => {
          setValue(event.target.value);
          setMessage("");
        }}
        maxLength={80}
        placeholder="e.g. Sean’s laptop"
        aria-describedby="nickname-help"
        disabled={saving}
        autoComplete="off"
      />
      <div className="nickname-actions">
        <button
          className="button"
          type="submit"
          disabled={saving || value.trim() === (device.nickname || "")}
        >
          {saving ? "Saving…" : "Save nickname"}
        </button>
        {device.nickname && (
          <button
            className="text-button"
            type="button"
            disabled={saving}
            onClick={() => void save("")}
          >
            Remove nickname
          </button>
        )}
      </div>
      {message && (
        <p
          className={failed ? "nickname-error" : "nickname-status"}
          role={failed ? "alert" : "status"}
        >
          {message}
        </p>
      )}
    </form>
  );
}

function AttachedClients({ clients, onOpen }: { clients: MeshClient[]; onOpen: (mac: string) => void }) {
  return <div className="attached-clients">{clients.map(d => <button key={d.mac} className={`attached-client${d.nickname ? "" : " needs-nickname"}`} onClick={() => onOpen(d.mac)}>
    <span><strong>{d.nickname || d.name || "Unnamed device"}</strong><small className="mono">{d.ip || d.mac}</small></span>
    <ConnectionTag value={d.connection} /><ChevronRight size={14} />
  </button>)}</div>;
}

function MeshConnections({ topology, error, onOpen, onEvidence }: { topology: Topology | null; error: string; onOpen: (mac: string) => void; onEvidence: (id: number) => void }) {
  return <section className="mesh-connections" aria-label="Devices by connection point">
    <div className="mesh-connections-heading"><div><span className="eyebrow">WHO CONNECTS WHERE</span><h3>Devices by connection point</h3></div><Badge tone={!topology || topology.stale || !!error ? "warning" : "neutral"}>{!topology || topology.stale || error ? "Unknown / stale" : topology.complete ? "Complete report" : "Partial report"}</Badge></div>
    <p className="metadata">{topology?.observed_at ? `Device report: ${fullDate(topology.observed_at)}. ` : "Awaiting connection-point observations. "}Orbi reports the node each device uses. Wired connections may pass through a switch; this does not identify a physical port.</p>
    {error && <p role="alert">{error}</p>}
    <div className="mesh-client-grid">{topology?.nodes.map(node => <article key={node.id} className="mesh-client-group">
      <div className="mesh-group-title">{node.kind === "router" ? <Router size={21} /> : <Radio size={21} />}<h4>{node.name}</h4><Badge>{error || node.stale ? "Unknown count" : node.count == null ? `${node.devices.length} matched` : `${node.count} devices`}</Badge></div>
      <p className="metadata">{node.kind === "router" ? "Router" : "Satellite"}{node.mac ? ` · ${node.mac}` : " · identity not yet reported"}</p>
      {(node.stale || error) && <p className="metadata">Current attachment is unknown; any entries below are from retained reports.</p>}
      <AttachedClients clients={node.devices} onOpen={onOpen} />
      {!node.devices.length && <p className="metadata">{node.count === 0 && !node.stale && !error ? "No devices reported on this node." : "No current device assignments confirmed."}</p>}
    </article>)}</div>
    {!!topology?.unassigned.length && <article className="mesh-client-group unassigned-clients"><div className="mesh-group-title"><HelpCircle size={21} /><h4>Unknown connection point</h4><Badge>{topology.unassigned.length} devices</Badge></div><p className="metadata">Missing, unrecognized or outdated node identity. These devices are not assumed to connect to the router.</p><AttachedClients clients={topology.unassigned} onOpen={onOpen} /></article>}
    <p className="metadata">Only devices in the latest device snapshot are included. Counts are partial if any assignments are unresolved. This is a periodic report, not a live connection test.</p>
    <EvidenceButton id={topology?.observation_id ?? null} onOpen={onEvidence}>View connection report</EvidenceButton>
  </section>;
}

function ConnectionHistory({ history, hours, onHours, onOpen }: {
  history: DeviceHistory["connection_history"] | undefined;
  hours: number; onHours: (hours: number) => void; onOpen: (id: number) => void;
}) {
  const names = { listed: "Listed by Orbi", not_listed: "Not in router list", unknown: "No recent evidence" };
  const titles = { first_seen: "First observed", baseline: "History begins", resumed: "Observation resumed", appeared: "Appeared in router list", disappeared: "Disappeared from router list" };
  return <section className="connection-history" aria-label="Connection history">
    <div className="connection-history-heading">
      <div><span className="eyebrow">PRESENCE OVER TIME</span><h4>Connection history</h4></div>
      <select aria-label="Connection history period" value={hours} onChange={e => onHours(Number(e.target.value))}>
        <option value={4}>Last 4 hours</option><option value={24}>Last 24 hours</option><option value={168}>Last 7 days</option>
      </select>
    </div>
    {!history ? <p>Restart the backend to load connection history.</p> : <>
      <div className="presence-metrics">
        <div><strong>{history.arrivals}</strong><span>Returns to list</span></div>
        <div><strong>{history.departures}</strong><span>Departures from list</span></div>
        <div><strong>{history.sample_count.toLocaleString()}</strong><span>Router snapshots</span></div>
      </div>
      <div className="presence-timeline" aria-label="Router presence timeline">
        {history.segments.map((s, i) => <button key={i} className={`presence-segment ${s.state}`}
          style={{ width: `${100 * (s.end - s.start) / (history.end - history.start)}%` }}
          aria-label={`${names[s.state]}: ${fullDate(s.start)} to ${fullDate(s.end)}`}
          title={`${names[s.state]} · ${fullDate(s.start)} → ${fullDate(s.end)}`}
          disabled={s.observation_id == null} onClick={() => s.observation_id != null && onOpen(s.observation_id)} />)}
      </div>
      <div className="presence-axis"><span>{date(history.start)}</span><span>{date(history.end)}</span></div>
      <div className="presence-legend">{Object.entries(names).map(([state, name]) => <span key={state}><i className={state} />{name}</span>)}</div>
      <p className="metadata">Times show when Orbi reported a change, not the exact connection or disconnection. Between polls, the last report is carried forward for up to {Math.round(history.gap_after_seconds / 60)} minutes; longer gaps are unknown. First observation is not a return.</p>
      {history.truncated && <p role="status">This busy window exceeds 6,000 snapshots. Earlier omitted history is shown as unknown.</p>}
      <div className="connection-changes">
        {history.changes.length ? history.changes.map(c => <article className={`connection-change ${c.kind}`} key={`${c.observation_id}-${c.kind}`}>
          <span className="change-marker" />
          <div><strong>{titles[c.kind]}</strong><time>{fullDate(c.at)}</time>
            <p>{c.kind === "resumed" ? "A collection gap or source change prevents a reliable connection-time estimate. " : ""}
              {c.listed ? "Device listed by Orbi." : "Device absent from the complete router list."}
              {(c.kind === "appeared" || c.kind === "disappeared") && c.previous_at != null && ` Previous report: ${fullDate(c.previous_at)}.`}
              {c.kind === "baseline" && " Earlier retained evidence is unavailable in this history."}
            </p>
            <div className="change-evidence"><EvidenceButton id={c.observation_id} onOpen={onOpen}>View report</EvidenceButton>
              {c.previous_observation_id != null && <EvidenceButton id={c.previous_observation_id} onOpen={onOpen}>Previous report</EvidenceButton>}
              <span className="metadata">{c.source}</span></div>
          </div>
        </article>) : <p className="metadata">{history.sample_count ? "No presence changes recorded in this window." : "No snapshots recorded in this window. Missing history is unknown."}</p>}
      </div>
    </>}
  </section>;
}

function EventActivity({ events, hours }: { events: Events; hours: number }) {
  const step = hours <= 24 ? 3600 : 86400;
  const end = Math.floor(Date.now() / 1000 / step) * step;
  const count = Math.ceil(hours * 3600 / step) + 1;
  const bins = Array.from({ length: count }, (_, i) => ({ at: end - (count - 1 - i) * step, count: 0 }));
  for (const item of events.hourly) {
    const at = Math.floor(item.at / step) * step;
    const bin = bins.find(b => b.at === at);
    if (bin) bin.count += item.count;
  }
  const max = Math.max(1, ...bins.map(b => b.count));
  const width = 680, height = 60, barWidth = width / bins.length;
  return <div className="event-activity">
    <div className="row"><strong>Retained activity</strong><span>By collection {step === 3600 ? "hour" : "day"} · before search filters</span></div>
    <svg viewBox={`0 0 ${width} ${height + 8}`} role="img" aria-label="Stored event counts over the selected collection period">
      {bins.map((b, i) => <rect key={b.at} x={i * barWidth} y={height - (b.count / max) * height} width={Math.max(1, barWidth - 3)} height={Math.max(2, b.count / max * height)} rx="2" className={b.count ? "event-bar" : "event-bar-empty"}>
        <title>{date(b.at)}: {b.count} retained events</title>
      </rect>)}
    </svg>
    <div className="presence-axis"><span>{date(bins[0].at)}</span><span>Now</span></div>
    <p>Empty bars mean no retained events, not proof that nothing happened. {events.retention_policy === "changes-v1" && "Routine DHCP activity is filtered out."}</p>
  </div>;
}

function App() {
  const initialPage = navigation.some(
    (n) => n.name === decodeURIComponent(location.hash.slice(1)),
  )
    ? decodeURIComponent(location.hash.slice(1))
    : "Overview";
  const [page, setPage] = useState(initialPage),
    [overview, setOverview] = useState<Overview | null>(null),
    [health, setHealth] = useState<Health | null>(null);
  const [devices, setDevices] = useState<DeviceList | null>(null),
    [satellites, setSatellites] = useState<SatelliteList | null>(null),
    [firmware, setFirmware] = useState<FirmwareStatus | null>(null),
    [topology, setTopology] = useState<Topology | null>(null),
    [events, setEvents] = useState<Events | null>(null),
    [config, setConfig] = useState<Configuration | null>(null),
    [usage, setUsage] = useState<Usage | null>(null);
  const [query, setQuery] = useState(""),
    [eventKind, setEventKind] = useState(""),
    [eventDevice, setEventDevice] = useState(""),
    [eventHours, setEventHours] = useState(24),
    [eventError, setEventError] = useState(""),
    [eventOffset, setEventOffset] = useState(0),
    [deviceQuery, setDeviceQuery] = useState(""),
    [devicePresence, setDevicePresence] = useState("all"),
    [deviceNode, setDeviceNode] = useState("all"),
    [historyHours, setHistoryHours] = useState(24),
    [hours, setHours] = useState(24);
  const [error, setError] = useState(""),
    [satelliteError, setSatelliteError] = useState(""),
    [firmwareError, setFirmwareError] = useState(""),
    [topologyError, setTopologyError] = useState(""),
    [refresh, setRefresh] = useState(0),
    [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<{
      kind: "observation" | "device" | "satellite";
      value: string;
      deviceMac?: string;
    } | null>(null),
    [detail, setDetail] = useState<Observation | DeviceHistory | SatelliteHistory | null>(null),
    [detailError, setDetailError] = useState("");
  const [deviceEvents, setDeviceEvents] = useState<Events | null>(null);
  const [deviceEventsError, setDeviceEventsError] = useState("");
  const [dark, setDark] = useState(
    localStorage.getItem("orbi-theme") === "dark",
  );
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("orbi-theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    const timer = setInterval(() => setRefresh((v) => v + 1), 15000);
    const changed = () =>
      setPage(
        navigation.some(
          (n) => n.name === decodeURIComponent(location.hash.slice(1)),
        )
          ? decodeURIComponent(location.hash.slice(1))
          : "Overview",
      );
    window.addEventListener("hashchange", changed);
    return () => {
      clearInterval(timer);
      window.removeEventListener("hashchange", changed);
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<Overview>("/overview", controller.signal),
      api<Health>("/health", controller.signal),
      api<DeviceList>("/devices", controller.signal),
      api<Configuration>("/configuration", controller.signal),
    ])
      .then(([o, h, d, c]) => {
        setOverview(o);
        setHealth(h);
        setDevices(d);
        setConfig(c);
        setError("");
      })
      .catch((e) => {
        if (e.name !== "AbortError")
          setError(
            "The local backend is unavailable. Displayed observations are cached; check the backend process.",
          );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refresh]);
  useEffect(() => {
    const c = new AbortController();
    api<FirmwareStatus>("/firmware", c.signal)
      .then(result => { setFirmware(result); setFirmwareError(""); })
      .catch(e => { if (e.name !== "AbortError") { setFirmware(null); setFirmwareError("Firmware status is unavailable. Check the backend process or restart after this update."); } });
    return () => c.abort();
  }, [refresh]);
  useEffect(() => {
    const c = new AbortController();
    api<Topology>("/topology", c.signal)
      .then(result => { setTopology(result); setTopologyError(""); })
      .catch(e => { if (e.name !== "AbortError") setTopologyError("Connection-point data is unavailable. Restart the backend after this update, or check collector health."); });
    return () => c.abort();
  }, [refresh]);
  useEffect(() => {
    const c = new AbortController();
    api<SatelliteList>("/satellites", c.signal)
      .then(result => { setSatellites(result); setSatelliteError(""); })
      .catch(e => { if (e.name !== "AbortError") setSatelliteError("Satellite data is unavailable. Restart the backend after this update, or check collector health."); });
    return () => c.abort();
  }, [refresh]);
  useEffect(() => {
    const c = new AbortController();
    api<Usage>(`/usage?hours=${hours}`, c.signal)
      .then(setUsage)
      .catch((e) => {
        if (e.name !== "AbortError") setUsage(null);
      });
    return () => c.abort();
  }, [hours, refresh]);
  useEffect(() => {
    const c = new AbortController();
    const timer = setTimeout(
      () =>
        api<Events>(
          `/events?q=${encodeURIComponent(query)}&kind=${encodeURIComponent(eventKind)}&hours=${eventHours}&offset=${eventOffset}&device_mac=${encodeURIComponent(eventDevice)}`,
          c.signal,
        )
          .then((result) => {
            if (eventDevice && result.device_mac !== eventDevice.toUpperCase()) throw new Error("Backend restart required");
            setEvents(result); setEventError("");
          })
          .catch((e) => {
            if (e.name !== "AbortError") {
              setEvents(null);
              setEventError("Logs could not be read. Check the backend and log-key Keychain access; collection never falls back to plaintext.");
            }
          }),
      180,
    );
    return () => {
      clearTimeout(timer);
      c.abort();
    };
  }, [query, eventKind, eventDevice, eventHours, eventOffset, refresh]);
  useEffect(() => {
    if (selected?.kind !== "device") { setDeviceEvents(null); return; }
    const c = new AbortController();
    api<Events>(`/events?device_mac=${encodeURIComponent(selected.value)}&hours=${historyHours}&limit=5`, c.signal)
      .then(result => {
        if (result.device_mac !== selected.value.toUpperCase()) throw new Error("Backend restart required");
        setDeviceEvents(result); setDeviceEventsError("");
      })
      .catch(e => { if (e.name !== "AbortError") { setDeviceEvents(null); setDeviceEventsError("Device events are unavailable. Restart the backend after an update, or check log-key access and collection health."); } });
    return () => c.abort();
  }, [selected, historyHours, refresh]);
  useEffect(() => {
    if (!selected) {
      dialog.current?.close();
      return;
    }
    setDetail(null);
    setDeviceEvents(null);
    setDeviceEventsError("");
    setDetailError("");
    dialog.current?.showModal();
  }, [selected]);
  useEffect(() => {
    if (!selected) return;
    const c = new AbortController();
    api<Observation | DeviceHistory | SatelliteHistory>(
      selected.kind === "observation"
        ? `/observations/${selected.value}`
        : `/${selected.kind === "satellite" ? "satellites" : "devices"}/${encodeURIComponent(selected.value)}?hours=${historyHours}`,
      c.signal,
    )
      .then((result) => {
        setDetail(result);
        setDetailError("");
      })
      .catch((e) => {
        if (e.name !== "AbortError")
          setDetailError(
            "This observation is unavailable or has expired under the retention policy.",
          );
      });
    return () => c.abort();
  }, [selected, refresh, historyHours]);
  const navigate = (name: string) => {
    location.hash = name;
    setPage(name);
  };
  const openEvidence = (id: number) =>
    setSelected({ kind: "observation", value: String(id) });
  const evidenceEntries = detail && "data" in detail ? detail.data[detail.kind === "satellites" ? "satellites" : "devices"] : null;
  const evidenceDevice = selected?.deviceMac && Array.isArray(evidenceEntries)
    ? evidenceEntries.find((device: RecordData) => typeof device?.mac === 'string' && device.mac.toUpperCase() === selected.deviceMac)
    : undefined;
  const satellitesStale = !satellites || satellites.stale || !!satelliteError;
  const associationFor = (mac: string) => topology?.observation_id === devices?.observation?.id && !topologyError ? topology?.associations[mac] : undefined;
  const info = overview?.snapshots.info,
    wan = overview?.snapshots.wan,
    up = overview?.snapshots.uptime;
  const internet = overview?.internet;
  const internetState = internet?.state || "unknown";
  const internetLabel = ({ reachable: "Internet reachable", failing: "Checks failing", checking: "Confirming reachability", unknown: "Internet status unknown" } as Record<string, string>)[internetState] || "Internet status unknown";
  const internetDetail = !internet?.enabled ? "External checks disabled" : internet.stale ? "Waiting for recent checks" : internetState === "reachable" ? "IPv4 reply received from collector" : internetState === "checking" ? "No replies yet · confirming across three checks" : internetState === "failing" ? "Both destinations missed three consecutive checks" : "Local check error · see Collector";
  const latest = health?.latest_runs.reduce(
    (last, run) => Math.max(last, run.finished_at || 0),
    0,
  );
  const healthy =
    !!latest &&
    Date.now() / 1000 - latest < 300 &&
    !health?.latest_runs.some((r) => r.status !== "ok") &&
    !error;
  const visibleDevices =
    devices?.items.filter((d) =>
      (devicePresence === "all" || (!devices.stale && !error && (devicePresence === "listed" ? !!d.present : !d.present))) &&
      (deviceNode === "all" || (!devices.stale && !error && !!d.present && (deviceNode === "unknown" ? associationFor(d.mac)?.state !== "reported" : associationFor(d.mac)?.state === "reported" && associationFor(d.mac)?.node_id === deviceNode))) &&
      `${d.nickname || ""} ${d.name} ${d.mac} ${d.ip} ${d.connection} ${connectionLabel(d.connection)} ${d.device_model || ""} ${d.device_type || ""} ${d.device_brand || ""}`
        .toLowerCase()
        .includes(deviceQuery.toLowerCase()),
    ) || [];
  const currentNav = navigation.find((n) => n.name === page)!;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a href="#Overview" className="brand">
          <span className="brand-mark">
            <Orbit size={26} />
          </span>
          <span>
            orbi<span className="brand-sub">OBSERVER</span>
          </span>
        </a>
        <div className="workspace">
          <span className="home-icon">
            <Router size={19} />
          </span>
          <div>
            <strong>Home network</strong>
            <span>{overview?.router_address || "172.16.0.1"}</span>
          </div>
          <ChevronRight size={15} />
        </div>
        <div className="nav-label">WORKSPACE</div>
        <nav aria-label="Main navigation">
          {navigation.map(({ name, icon: Icon }) => (
            <button
              className={`nav-item ${page === name ? "active" : ""}`}
              aria-label={name}
              aria-current={page === name ? "page" : undefined}
              key={name}
              onClick={() => navigate(name)}
            >
              <Icon size={19} strokeWidth={1.65} />
              <span>{name}</span>
              {name === "Devices" && overview?.device_count != null && (
                <span className="nav-count">{overview.device_count}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="local-note">
            <ShieldCheck size={20} />
            <div>
              <strong>Yours. Locally.</strong>
              <p>
                Read-only monitoring.
                <br />
                {health?.telegram?.enabled ? "Telegram alerts enabled." : "History stored locally."}
              </p>
            </div>
          </div>
          <button
            className="collector-state"
            onClick={() => navigate("Collector")}
          >
            <span className={`status-dot ${healthy ? "good" : "waiting"}`} />
            <div>
              <strong>
                {overview?.mode === "demo"
                  ? "Fixture preview"
                  : healthy
                    ? "Collector reporting"
                    : "Awaiting collector"}
              </strong>
              <span>{relative(latest)}</span>
            </div>
            <ChevronRight size={14} />
          </button>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            Home network <ChevronRight size={14} />
            <span>{page}</span>
          </div>
          <div className="top-actions">
            <span className="local-pill">
              <span className="status-dot good" />
              LOCAL DASHBOARD
            </span>
            <button
              className="icon-button"
              onClick={() => setDark(!dark)}
              aria-label={dark ? "Use light theme" : "Use dark theme"}
            >
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </button>
          </div>
        </header>
        <main>
          <div className="page-heading">
            <div>
              <span className="eyebrow">
                HOME NETWORK /{" "}
                {page === "Overview" ? "AT A GLANCE" : page.toUpperCase()}
              </span>
              <h1>{page === "Overview" ? "A little peace of mind." : page}</h1>
              <p>{currentNav.description}</p>
            </div>
            <button
              className="button"
              onClick={() => setRefresh((v) => v + 1)}
              title="Reload stored observations; does not poll the router"
            >
              <RefreshCw size={15} />
              Refresh view
            </button>
          </div>
          {overview?.mode === "demo" && (
            <div className="notice demo">
              <span className="notice-icon">
                <Orbit size={18} />
              </span>
              <div>
                <strong>You’re exploring a simulated network.</strong>
                <span>
                  {" "}
                  All devices, events and traffic below are fixtures. No live
                  router telemetry has been verified.
                </span>
              </div>
              <Badge tone="neutral">DEMO</Badge>
            </div>
          )}
          {error && (
            <div className="notice warning" role="alert">
              <HelpCircle size={20} />
              {error}
            </div>
          )}
          {!loading && !overview && (
            <Empty icon={Server} title="Connect to your local backend">
              Start the app with <code>make dev</code>, then refresh this view.
            </Empty>
          )}
          {loading && !overview && (
            <div className="loading">Loading your local observations…</div>
          )}
          {overview && (
            <>
              {page === "Overview" && (
                <>
                  {firmware?.items.some(n => n.catalog?.data?.support_status === "end_of_service") && <div className="notice warning firmware-overview-notice"><ShieldCheck size={20} /><span><strong>Your mesh has hardware marked end of service.</strong> Latest firmware and ongoing security support are different.</span><button className="text-button" onClick={() => navigate("Firmware")}>View firmware & support <ChevronRight size={14} /></button></div>}
                  <div className="stat-grid">
                    <Stat
                      icon={Monitor}
                      label="ATTACHED DEVICES"
                      value={known(overview.device_count)}
                      detail={
                        devices?.stale
                          ? "Snapshot stale or unavailable"
                          : "Present in the latest snapshot"
                      }
                      action={() => navigate("Devices")}
                    />
                    <Stat
                      icon={Globe2}
                      label="INTERNET REACHABILITY"
                      value={internetState === "reachable" ? "Reachable" : internetState === "failing" ? "Checks failing" : internetState === "checking" ? "Checking" : "Unknown"}
                      detail={internetDetail}
                      action={() => internet?.observation ? openEvidence(internet.observation.id) : navigate("Collector")}
                    />
                    <Stat
                      icon={Router}
                      label="FIRMWARE"
                      value={known(info?.data.firmware)}
                      detail={
                        info
                          ? `${known(info.data.model)} · ${overview.stale.info ? "stale snapshot" : relative(info.at)}`
                          : "Expected V2.7.6.6 · not observed"
                      }
                      action={() => navigate("Firmware")}
                    />
                    <Stat
                      icon={Clock3}
                      label="ROUTER UPTIME"
                      value={uptime(up?.data.uptime_seconds)}
                      detail={
                        up
                          ? `At last sample · ${relative(up.at)}`
                          : "Uptime source unverified"
                      }
                      action={() =>
                        up ? openEvidence(up.id) : navigate("Collector")
                      }
                    />
                  </div>
                  <div className="overview-grid">
                    <UsageChart
                      usage={usage}
                      hours={hours}
                      setHours={setHours}
                      compact
                    />
                    <Panel
                      title="Your network"
                      eyebrow="CONNECTION SNAPSHOT"
                      action={
                        <Badge
                          tone={internetState === "reachable" ? "positive" : internetState === "failing" ? "warning" : "neutral"}
                        >
                          {internetLabel}
                        </Badge>
                      }
                      className="network-panel"
                    >
                      <div className="network-node">
                        <span className="node-icon">
                          <Globe2 size={24} />
                        </span>
                        <div>
                          <strong>Internet</strong>
                          <span>
                            {internetDetail}
                          </span>
                          <span>{overview.stale.wan ? "Orbi WAN report: unverified" : `Orbi WAN report: ${known(wan?.data.wan_status)}`}</span>
                          {internet?.observation && <button className="text-button" onClick={() => openEvidence(internet.observation!.id)}>Check evidence · {relative(internet.observation.at)}<ChevronRight size={13} /></button>}
                        </div>
                      </div>
                      <div className="network-wire" />
                      <div className="network-node primary-node">
                        <span className="node-icon">
                          <Router size={27} />
                        </span>
                        <div>
                          <strong>
                            Orbi{" "}
                            {known(info?.data.model || overview.expected_model)}
                          </strong>
                          <span className="mono">
                            {overview.router_address}
                          </span>
                        </div>
                        <Badge>{info ? "Router" : "Expected"}</Badge>
                      </div>
                      <div className="network-branches">
                        <div>
                          <Monitor size={22} />
                          <strong>
                            {known(overview.device_count)} devices
                          </strong>
                          <span>
                            {devices?.stale
                              ? "Stale / unknown"
                              : "Latest snapshot"}
                          </span>
                        </div>
                        <div>
                          <Radio size={22} />
                          <strong>{satellitesStale ? "—" : satellites.items.filter(s => s.present).length} satellites</strong>
                          <button className="text-button" onClick={() => navigate("Satellites")}>
                            {satellitesStale ? "View collection status" : "Explore your mesh"}<ChevronRight size={13} />
                          </button>
                        </div>
                      </div>
                      <button
                        className="network-footer"
                        onClick={() => navigate("Collector")}
                      >
                        Explore collection capabilities
                        <ChevronRight size={15} />
                      </button>
                    </Panel>
                  </div>
                  <div className="lower-grid">
                    <Panel
                      title="Worth a look"
                      eyebrow="DETERMINISTIC FINDINGS"
                      action={<Badge>{overview.findings.length} recent</Badge>}
                    >
                      <Findings
                        items={overview.findings.slice(0, 4)}
                        onOpen={openEvidence}
                      />
                    </Panel>
                    <Panel
                      title="Recently seen"
                      action={
                        <button
                          className="text-button"
                          onClick={() => navigate("Devices")}
                        >
                          All devices
                          <ChevronRight size={15} />
                        </button>
                      }
                    >
                      <div className="recent-devices">
                        {devices?.items.length ? (
                          devices.items.slice(0, 5).map((d) => (
                            <button
                              className={`recent-device${d.nickname ? "" : " needs-nickname"}`}
                              key={d.mac}
                              onClick={() =>
                                setSelected({ kind: "device", value: d.mac })
                              }
                            >
                              <span className="device-avatar">
                                {d.connection === "Wired" ? (
                                  <Cable size={19} />
                                ) : (
                                  <Wifi size={19} />
                                )}
                              </span>
                              <span>
                                <strong>
                                  {d.nickname || d.name || "Unnamed device"}
                                </strong>
                                {d.nickname && (
                                  <small className="router-name">
                                    Router: {d.name || "Unnamed device"}
                                  </small>
                                )}
                                <span className="mono">{d.ip || d.mac}</span>
                                <ConnectionTag value={d.connection} />
                              </span>
                              <span className="device-recency">
                                <Badge tone={devices?.stale || error ? "warning" : d.present ? "positive" : "neutral"}>
                                  {devices?.stale || error ? "Unknown" : d.present ? "Listed by Orbi" : "Not in latest list"}
                                </Badge>
                                {relative(d.last_seen)}
                                <ChevronRight size={14} />
                              </span>
                            </button>
                          ))
                        ) : (
                          <Empty icon={Monitor} title="No devices observed">
                            A successful attached-device snapshot will populate
                            your inventory.
                          </Empty>
                        )}
                      </div>
                      <p className="panel-note">
                        Presence is an observation, not a continuous connection
                        test.
                      </p>
                    </Panel>
                  </div>
                </>
              )}
              {page === "Satellites" && <>
                <Panel title="Your mesh network" eyebrow="SATELLITES" action={<Badge tone={satellitesStale ? "warning" : "positive"}>{satellitesStale ? "Unknown / stale" : `${satellites.items.filter(s => s.present).length} listed by Orbi`}</Badge>}>
                  <div className="mesh-intro">
                    <span className="node-icon"><Router size={25} /></span>
                    <div><strong>Orbi {known(info?.data.model || overview?.expected_model)}</strong><p>Satellite backhaul connects these nodes to your network.</p></div>
                    <span className="metadata">{satellites?.observation ? `Last collected ${relative(satellites.observation.at)}` : "Awaiting first collection"}</span>
                  </div>
                  {satelliteError && <p className="panel-note" role="alert">{satelliteError}</p>}
                  {satellites?.observation && satellitesStale && <p className="panel-note" role="status">Collection is stale. The cards show the last known reports, not current connection status.</p>}
                  {!satellites?.enabled && satellites && <p className="panel-note">Satellite collection is disabled in local settings.</p>}
                  {satellites && !satellites.observation && <p className="panel-note">{label(satellites.capability.state)} · {satellites.capability.detail}</p>}
                  {satellites?.items.length ? <div className="satellite-grid">{satellites.items.map(s => {
                    const old = satellitesStale || !s.present;
                    return <article className="satellite-card" key={s.mac}>
                      <div className="satellite-heading"><span className="satellite-icon"><Radio size={27} /></span><Badge tone={old ? "neutral" : "positive"}>{satellitesStale ? "Unknown presence" : s.present ? "Listed by Orbi" : "Not in latest list"}</Badge></div>
                      <h3>{s.name || "Unnamed satellite"}</h3><p className="satellite-subtitle">{s.model || "Model unknown"}<span>·</span><span className="mono">{s.ip || "Unknown IP"}</span></p>
                      <div className="backhaul-report"><span>Backhaul{old ? " · last report" : " · Orbi report"}</span><strong>{s.backhaul_status === "good" ? "Good" : "Unknown"}</strong><ConnectionTag value={s.connection} /></div>
                      <dl className="satellite-facts"><div><dt>Firmware</dt><dd>{s.firmware || "Unknown"}</dd></div><div><dt>Hops</dt><dd>{s.hops ?? "Unknown"}</dd></div><div><dt>MAC address</dt><dd className="mono">{s.mac}</dd></div><div><dt>Last observed</dt><dd title={fullDate(s.last_seen)}>{relative(s.last_seen)}</dd></div></dl>
                      <button className="satellite-open" onClick={() => { setHistoryHours(24); setSelected({kind: "satellite", value: s.mac}); }}>Details & connection history<ChevronRight size={16} /></button>
                    </article>;
                  })}</div> : <Empty icon={Radio} title={satellites?.observation ? "No satellites in the latest report" : "No satellite observations yet"}>{satellites?.observation ? "Orbi returned an empty satellite list." : "A successful read will show your satellites here. Check Collector for capability status."}</Empty>}
                  <MeshConnections topology={topology} error={topologyError} onOpen={mac => setSelected({kind: "device", value: mac})} onEvidence={openEvidence} />
                  <p className="panel-note">Presence means Orbi listed the satellite. Backhaul describes its network connection; it is not an Internet speed measurement. Unknown status codes remain unknown.</p>
                </Panel>
              </>}
              {page === "Devices" && (
                <Panel
                  title="Device inventory"
                  action={
                    <Badge>{devices?.items.length || 0} remembered</Badge>
                  }
                >
                  <div className="toolbar">
                    <label className="search">
                      <Search size={18} />
                      <input
                        aria-label="Search devices"
                        placeholder="Find a name, brand, model or address…"
                        value={deviceQuery}
                        onChange={(e) => setDeviceQuery(e.target.value)}
                      />
                    </label>
                    <select aria-label="Device presence filter" value={devicePresence} onChange={e => setDevicePresence(e.target.value)}>
                      <option value="all">All remembered devices</option>
                      <option value="listed">Currently listed by Orbi</option>
                      <option value="absent">Not in latest router list</option>
                    </select>
                    <select aria-label="Connection point filter" value={deviceNode} onChange={e => setDeviceNode(e.target.value)}>
                      <option value="all">All connection points</option>
                      {topology?.nodes.map(n => <option key={n.id} value={n.id}>{n.name}</option>)}
                      <option value="unknown">Unknown · listed devices</option>
                    </select>
                    <Badge tone={devices?.stale ? "warning" : "neutral"}>
                      {devices?.stale
                        ? "Stale / unknown presence"
                        : `Router snapshot: ${devices?.observation ? fullDate(devices.observation.at) : "unavailable"}`}
                    </Badge>
                  </div>
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>DEVICE</th>
                          <th>ADDRESS</th>
                          <th>CONNECTION / BAND</th>
                          <th>CONNECTED TO</th>
                          <th>
                            LINK RATE{" "}
                            <span title="Wi-Fi negotiation rate, not Internet throughput">
                              ⓘ
                            </span>
                          </th>
                          <th>FIRST SEEN</th>
                          <th>LAST SEEN</th>
                          <th>PRESENCE</th>
                        </tr>
                      </thead>
                      <tbody>
                        {visibleDevices.map((d) => (
                          <tr key={d.mac} className={d.nickname ? undefined : "needs-nickname"}>
                            <td>
                              <button
                                className="device-name"
                                aria-label={d.nickname || d.name || "Unnamed device"}
                                onClick={() =>
                                  setSelected({ kind: "device", value: d.mac })
                                }
                              >
                                <Monitor size={18} />
                                <span>
                                  <strong>
                                    {d.nickname || d.name || "Unnamed device"}
                                  </strong>
                                  {d.nickname && (
                                    <small>
                                      Router: {d.name || "Unnamed device"}
                                    </small>
                                  )}
                                  <small className="device-identification" title="Model and type reported by Orbi">
                                    {[d.device_model, d.device_type].filter(Boolean).join(" · ") || "Model / type unknown"}
                                  </small>
                                  <small title={d.details_observed_at != null ? `Reported by Orbi: ${fullDate(d.details_observed_at)}` : "No brand reported by Orbi"}>
                                    Orbi brand: {d.device_brand || "Unknown"}
                                  </small>
                                  <small>
                                    {d.locally_administered_mac
                                      ? "Locally administered MAC"
                                      : "Hardware MAC"}
                                  </small>
                                  <ConnectionTag value={d.connection} />
                                </span>
                              </button>
                            </td>
                            <td>
                              <span className="mono">{d.ip || "Unknown"}</span>
                              <small className="mono">{d.mac}</small>
                            </td>
                            <td>{connectionLabel(d.connection)}</td>
                            <td className="connection-point-cell">
                              {associationFor(d.mac)?.state === "reported" && !devices?.stale && !error ? <><strong>{associationFor(d.mac)?.node_name}</strong><small>{associationFor(d.mac)?.node_kind === "router" ? "Router" : "Satellite"}</small></> : <span>{devices?.stale || error || topologyError ? "Unknown / stale" : !d.present ? "Not in latest list" : "Unknown"}</span>}
                            </td>
                            <td className="mono">
                              {d.link_rate_mbps == null
                                ? "—"
                                : `${d.link_rate_mbps} Mbps`}
                            </td>
                            <td title={fullDate(d.first_seen)}>
                              {date(d.first_seen)}
                            </td>
                            <td title={fullDate(d.last_seen)}>
                              {relative(d.last_seen)}
                            </td>
                            <td>
                              <Badge
                                tone={
                                  devices?.stale
                                    ? "warning"
                                    : d.present
                                      ? "positive"
                                      : "neutral"
                                }
                              >
                                {devices?.stale
                                  ? "Unknown"
                                  : d.present
                                    ? "Listed by Orbi"
                                    : "Not in snapshot"}
                              </Badge>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {!visibleDevices.length && (
                    <Empty
                      icon={Monitor}
                      title={
                        (devices?.stale || error) && devicePresence !== "all"
                          ? "Current presence is unknown"
                          : deviceQuery || devicePresence !== "all" || deviceNode !== "all"
                          ? "No matching devices"
                          : "No devices observed yet"
                      }
                    >
                      Only successful complete snapshots change device presence.
                      Failed reads never mark devices absent.
                    </Empty>
                  )}
                  <p className="panel-note">
                    History keeps devices after they leave. Presence filters use the latest fresh router list. Open a device for its connection timeline.
                    {" "}
                    Orange highlights devices without a local nickname. Select a device to add one. Identity follows
                    MAC address. Private / randomized addresses may represent
                    the same physical device. Link rate is not measured
                    throughput.
                  </p>
                </Panel>
              )}
              {page === "Events" && (
                <Panel
                  title="Router event journal"
                  action={<Badge>{events?.total ?? "—"}{events?.search_truncated ? "+" : ""} matching</Badge>}
                >
                  <div className="toolbar">
                    <label className="search">
                      <Search size={18} />
                      <input
                        aria-label="Search events"
                        placeholder="Find a device, address or event…"
                        value={query}
                        onChange={(e) => {
                          setQuery(e.target.value);
                          setEventOffset(0);
                        }}
                      />
                    </label>
                    <label className="filter">
                      <ListFilter size={16} />
                      <select
                        aria-label="Event category"
                        value={eventKind}
                        onChange={(e) => {
                          setEventKind(e.target.value);
                          setEventOffset(0);
                        }}
                      >
                        <option value="">All categories</option>
                        {[
                          "router_security_label",
                          "dhcp_ip_changed",
                          "dhcp_lease",
                          "internet_connected",
                          "admin_connection",
                          "disconnect",
                          "port_mapping",
                          "router",
                        ].map((k) => (
                          <option key={k} value={k}>
                            {eventLabel(k)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <select aria-label="Event collection period" value={eventHours} onChange={e => { setEventHours(Number(e.target.value)); setEventOffset(0); }}>
                      <option value={4}>Collected: last 4 hours</option><option value={24}>Collected: last 24 hours</option><option value={168}>Collected: last 7 days</option><option value={2160}>Collected: last 90 days</option>
                    </select>
                    <select aria-label="Event device" value={eventDevice} onChange={e => { setEventDevice(e.target.value); setEventOffset(0); }}>
                      <option value="">All devices and router events</option>
                      {devices?.items.map(d => <option key={d.mac} value={d.mac}>{d.nickname || d.name || d.mac}</option>)}
                    </select>
                  </div>
                  <div className="log-storage-note">
                    <ShieldCheck size={17} />
                    <span>{overview?.mode === "demo" ? "Simulated log fixtures" : events?.storage === "encrypted" ? "Log contents encrypted at rest · Key stored in macOS Keychain" : "Encrypted log storage requires the local Keychain key"}
                    <small>Timestamps and categories remain available for counts. Message searches run locally in memory.</small></span>
                  </div>
                  {!!events?.summary.length && <><p className="inline-note">Stored events by category · selected collection period, before search filters</p><div className="log-category-counts" aria-label="Event counts for selected collection period">
                    {events.summary.map(s => <button key={s.kind} className="log-category-count" onClick={() => { setEventKind(s.kind); setEventOffset(0); }}>
                      <strong>{s.count.toLocaleString()}</strong><span>{eventLabel(s.kind)}</span>
                    </button>)}
                  </div></>}
                  {events && <EventActivity events={events} hours={eventHours} />}
                  {eventError && <p className="inline-note" role="alert">{eventError}</p>}
                  {events?.search_truncated && <p className="inline-note" role="status">Search covers the newest 10,000 events in this period and category. Narrow the filters for older matches; counts above cover the full period.</p>}
                  <div className="inline-note">
                    <ShieldCheck size={17} />
                    {events?.retention_policy === "changes-v1" ? "Routine DHCP renewals are discarded. Initial leases establish a private baseline; only address changes become events." : "DHCP filtering is not active in the latest snapshot yet. Restart the collector after this update and clean up old DHCP history."} Router warnings are not confirmed attacks. The collector’s own logins may appear as router access.
                  </div>
                  {events?.items.length ? (
                    <div className="event-list">
                      {events.items.map((e) => (
                        <article className="event" key={e.id}>
                          <span
                            className={`event-icon ${e.kind === "router_security_label" ? "amber" : ""}`}
                          >
                            {e.kind === "router_security_label" ? (
                              <ShieldCheck size={18} />
                            ) : (
                              <FileClock size={18} />
                            )}
                          </span>
                          <div>
                            <div className="row start">
                              <Badge
                                tone={
                                  e.kind === "router_security_label"
                                    ? "warning"
                                    : "neutral"
                                }
                              >
                                {eventLabel(e.kind)}
                              </Badge>
                              <time
                                title={e.event_at || fullDate(e.observed_at)}
                              >
                                {e.event_at
                                  ? new Date(e.event_at).toLocaleString()
                                  : e.interpretation?.router_time ? `${e.interpretation.router_time} · timezone unverified` : `Collected ${date(e.observed_at)}`}
                              </time>
                            </div>
                            <div className="event-readable">
                              <strong>{e.interpretation?.title || "Router event"}</strong>
                              {e.device && <button className="text-button event-device" onClick={() => setSelected({ kind: "device", value: e.device!.mac })}>{e.device.nickname || e.device.name || e.device.mac}<ChevronRight size={14} /></button>}
                              {e.change ? <p className="mono event-address-change">{e.change.previous_ip} <span>→</span> {e.change.ip}</p> : e.interpretation?.ip && <p className="mono">{e.interpretation.ip}</p>}
                              {!e.device && e.interpretation?.mac && <p className="metadata">Device not yet matched · {e.interpretation.mac}</p>}
                              <p className="metadata">{e.interpretation?.explanation || "Open the original report for details."}</p>
                            </div>
                            <details className="event-original"><summary>Original router message</summary><p>{e.message}</p></details>
                            <div className="row start">
                              <EvidenceButton
                                id={e.observation_id}
                                onOpen={openEvidence}
                              />
                              <span className="metadata">
                                {label(e.time_quality)}
                              </span>
                            </div>
                          </div>
                        </article>
                      ))}
                    </div>
                  ) : (
                    <Empty
                      icon={FileClock}
                      title={
                        query || eventKind || eventDevice
                          ? "No matching events"
                          : events?.snapshot ? "No retained events" : "No events collected yet"
                      }
                    >
                      {events?.snapshot ? "No retained events match these filters. Device links require an explicit MAC in the report; an IP alone is not enough. Counts cover the selected collection period before filters." : "Run orbi logs-setup locally to provision encryption and enable collection. Existing router logging determines which categories are available."}
                    </Empty>
                  )}
                  <div className="pagination">
                    <span>
                      {events?.stale
                        ? "Log snapshot stale / unavailable"
                        : `Collected ${relative(events?.snapshot?.at)}`}{" "}
                      · {known(events?.snapshot?.data.deduplication)}
                    </span>
                    <div>
                      <button
                        className="button"
                        disabled={eventOffset === 0}
                        onClick={() =>
                          setEventOffset(Math.max(0, eventOffset - 50))
                        }
                      >
                        Previous
                      </button>
                      <button
                        className="button"
                        disabled={!events || eventOffset + 50 >= events.total}
                        onClick={() => setEventOffset(eventOffset + 50)}
                      >
                        Next
                      </button>
                    </div>
                  </div>
                </Panel>
              )}
              {page === "Configuration" && (
                <div className="config-grid">
                  <Panel
                    title="Selected configuration"
                    eyebrow="NON-SECRET FIELDS"
                    action={
                      <Badge tone={config?.stale ? "warning" : "neutral"}>
                        {config?.stale ? "Stale / unknown" : "Latest snapshot"}
                      </Badge>
                    }
                  >
                    {config?.snapshot ? (
                      <>
                        <dl className="config-values">
                          {Object.entries(config.snapshot.data).map(
                            ([key, value]) => (
                              <div key={key}>
                                <dt>{label(key)}</dt>
                                <dd>
                                  {typeof value === "object"
                                    ? JSON.stringify(value)
                                    : known(value)}
                                </dd>
                              </div>
                            ),
                          )}
                        </dl>
                        <div className="panel-footer">
                          <EvidenceButton
                            id={config.snapshot.id}
                            onOpen={openEvidence}
                          />
                        </div>
                      </>
                    ) : (
                      <Empty icon={Settings2} title="No configuration baseline">
                        Only selected non-secret fields are collected. Missing
                        values remain unknown.
                      </Empty>
                    )}
                    <p className="panel-note">
                      Port mappings are unverified and not collected. Full
                      router configuration backups are never retained.
                    </p>
                  </Panel>
                  <Panel
                    title="Change history"
                    action={
                      <Badge>{config?.changes.length || 0} changes</Badge>
                    }
                  >
                    {config?.changes.length ? (
                      <div className="diffs">
                        {config.changes.map((f) => {
                          let changes: {
                            field: string;
                            before: unknown;
                            after: unknown;
                          }[] = [];
                          try {
                            changes = JSON.parse(f.detail);
                          } catch {
                            /* Historic plain-text findings. */
                          }
                          return (
                            <article key={f.id}>
                              <div className="row">
                                <h3>{f.title}</h3>
                                <time>{date(f.at)}</time>
                              </div>
                              {changes.map((c) => (
                                <div className="diff" key={c.field}>
                                  <span>{label(c.field)}</span>
                                  <code className="before">
                                    − {JSON.stringify(c.before)}
                                  </code>
                                  <code className="after">
                                    + {JSON.stringify(c.after)}
                                  </code>
                                </div>
                              ))}
                              <div className="row start">
                                <EvidenceButton
                                  id={f.previous_observation_id}
                                  onOpen={openEvidence}
                                >
                                  Before
                                </EvidenceButton>
                                <EvidenceButton
                                  id={f.observation_id}
                                  onOpen={openEvidence}
                                >
                                  After
                                </EvidenceButton>
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    ) : (
                      <Empty icon={CheckCheck} title="No observed changes">
                        Comparable fields will show their before and after
                        values here.
                      </Empty>
                    )}
                  </Panel>
                </div>
              )}
              {page === "Usage" && (
                <>
                  <UsageChart usage={usage} hours={hours} setHours={setHours} />
                  <div className="usage-bottom">
                    <Panel
                      title="Traffic Meter totals"
                      action={
                        <Badge tone={usage?.stale ? "warning" : "neutral"}>
                          {usage?.stale ? "Stale / unknown" : "Latest sample"}
                        </Badge>
                      }
                    >
                      {usage?.meter ? (
                        <>
                          <div className="meter-grid">
                            {Object.entries(usage.meter.data.totals).map(
                              ([key, value]) => (
                                <div key={key}>
                                  <span>{label(key)}</span>
                                  <strong>
                                    {value == null
                                      ? "Unknown"
                                      : value.toLocaleString()}
                                  </strong>
                                  <small>{usage.meter!.data.unit}</small>
                                </div>
                              ),
                            )}
                          </div>
                          <div className="panel-footer">
                            <EvidenceButton
                              id={usage.meter.id}
                              onOpen={openEvidence}
                            />
                            <span className="metadata">
                              {date(usage.meter.at)}
                            </span>
                          </div>
                        </>
                      ) : (
                        <Empty icon={Activity} title="Traffic Meter unverified">
                          If Traffic Meter is disabled, enable it manually only
                          if you want the feature. Observer will never enable it
                          for you.
                        </Empty>
                      )}
                    </Panel>
                    <Panel title="Measurement boundaries">
                      <div className="measure-notes">
                        <div>
                          <Check size={18} />
                          <p>
                            <strong>Totals and rates are different.</strong>{" "}
                            Daily and monthly Traffic Meter values are
                            snapshots, not cumulative byte counters for
                            throughput.
                          </p>
                        </div>
                        <div>
                          <HelpCircle size={18} />
                          <p>
                            <strong>Per-device usage is unavailable.</strong>{" "}
                            Wi-Fi link rates do not tell us how much data a
                            device used.
                          </p>
                        </div>
                        <div>
                          <Clock3 size={18} />
                          <p>
                            <strong>Baselines need time.</strong> Usage findings
                            require 360 valid counter intervals. Resets, reboot
                            epochs and gaps restart rate calculation.
                          </p>
                        </div>
                      </div>
                    </Panel>
                  </div>
                </>
              )}
              {page === "Firmware" && <Panel title="Firmware & support" eyebrow="RELEASES & SECURITY SUPPORT"><FirmwareView status={firmware} error={firmwareError} openEvidence={(id, mac) => setSelected({kind: "observation", value: String(id), deviceMac: mac})} /></Panel>}
              {page === "Collector" && health && (
                <>
                  <div className="health-strip">
                    <div>
                      <Database size={20} />
                      <span>
                        Retention<strong>{health.retention_days} days</strong>
                      </span>
                    </div>
                    <div>
                      <Clock3 size={20} />
                      <span>
                        Polling
                        <strong>
                          {health.intervals.logs}s logs ·{" "}
                          {health.intervals.status}s status
                        </strong>
                      </span>
                    </div>
                    <div>
                      <ShieldCheck size={20} />
                      <span>
                        Router TLS
                        <strong>
                          {health.tls_mode === "pinned"
                            ? "Certificate pin"
                            : health.tls_mode === "insecure"
                              ? "Explicit exception"
                              : "System validation"}
                        </strong>
                      </span>
                    </div>
                    <div>
                      <Globe2 size={20} />
                      <span>
                        Router timezone<strong>{health.router_timezone}</strong>
                      </span>
                    </div>
                  </div>
                  {health.telegram && <Panel title="Telegram device alerts" action={<Badge tone={health.telegram.delivery?.error ? "warning" : health.telegram.enabled ? "positive" : "neutral"}>{health.telegram.enabled ? "Enabled" : "Off"}</Badge>}>
                    <div className="panel-note">
                      <p>{health.telegram.enabled ? "New devices, observed returns, and confirmed departures can send alerts to your paired private chat. Departure alerts include an estimated observed duration; collection gaps remain unknown." : "Optional: run orbi telegram-setup in your terminal to pair your bot."}</p>
                      <p>{health.telegram.counts.pending || 0} pending · {health.telegram.counts.sent || 0} sent · {health.telegram.counts.failed || 0} failed · {health.telegram.counts.expired || 0} expired</p>
                      {health.telegram.delivery?.error && <p role="status">Delivery issue: {health.telegram.delivery.error}. Check local setup or run orbi telegram-test with the collector stopped.</p>}
                      {health.telegram.delivery && <p>Last delivery check: {fullDate(health.telegram.delivery.at)}{health.telegram.next_attempt_at > Date.now() / 1000 && <> · Next attempt no earlier than {fullDate(health.telegram.next_attempt_at)}</>}</p>}
                      <p>When enabled, alerts share device name, IP, MAC and observation time with Telegram. Raw router logs and the router password stay local.</p>
                    </div>
                  </Panel>}
                  <Panel
                    title="Capability assessment"
                    action={<Badge>RBR40 · firmware-specific</Badge>}
                  >
                    <div className="table-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>CAPABILITY</th>
                            <th>EVIDENCE STATUS</th>
                            <th>COLLECTION</th>
                            <th>DETAILS & LIMITATIONS</th>
                            <th>OBSERVATION</th>
                          </tr>
                        </thead>
                        <tbody>
                          {health.capabilities.map((c) => (
                            <tr key={c.name}>
                              <td className="cap-name">{label(c.name)}</td>
                              <td>
                                <Badge
                                  tone={
                                    c.state === "verified"
                                      ? "positive"
                                      : ["error", "prerequisite"].includes(
                                            c.state,
                                          )
                                        ? "warning"
                                        : "neutral"
                                  }
                                >
                                  {label(c.state)}
                                </Badge>
                              </td>
                              <td>{c.enabled ? "Enabled" : "Not scheduled"}</td>
                              <td className="cap-detail">{label(c.detail)}</td>
                              <td>
                                <EvidenceButton
                                  id={c.observation_id}
                                  onOpen={openEvidence}
                                >
                                  Inspect
                                </EvidenceButton>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p className="panel-note">
                      “Supported, unverified” means a response parsed
                      successfully. “Verified” additionally requires a local
                      comparison against the admin UI on the same firmware.
                    </p>
                  </Panel>
                  <Panel
                    title="Collection runs"
                    action={
                      <span className="metadata">
                        Most recent 100 · configuration hourly
                      </span>
                    }
                  >
                    <div className="table-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>STARTED</th>
                            <th>COLLECTOR</th>
                            <th>RESULT</th>
                            <th>DURATION</th>
                            <th>DETAIL</th>
                            <th>EVIDENCE</th>
                          </tr>
                        </thead>
                        <tbody>
                          {health.runs.map((r) => (
                            <tr key={r.id}>
                              <td>{date(r.started_at)}</td>
                              <td>{label(r.group_name)}</td>
                              <td>
                                <Badge
                                  tone={
                                    r.status === "ok" ? "positive" : "warning"
                                  }
                                >
                                  {r.status}
                                </Badge>
                              </td>
                              <td className="mono">
                                {r.duration_ms == null
                                  ? "—"
                                  : `${Math.round(r.duration_ms)} ms`}
                              </td>
                              <td>
                                {r.error ? label(r.error) : "Parsed and stored"}
                              </td>
                              <td>
                                <EvidenceButton
                                  id={r.observation_id}
                                  onOpen={openEvidence}
                                >
                                  Inspect
                                </EvidenceButton>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {!health.runs.length && (
                      <Empty icon={Database} title="Collector ready for setup">
                        Provision local credentials, validate the certificate,
                        then run <code>orbi collect --once</code>.
                      </Empty>
                    )}
                  </Panel>
                </>
              )}
            </>
          )}
          <footer className="page-footer">
            <span>
              <Orbit size={15} />
              Orbi Observer<span className="footer-divider">/</span>Quietly
              keeping track.
            </span>
            <span>
              Stored locally · Read-only ·{" "}
              {overview?.mode === "demo"
                ? "Simulated observations"
                : "No external analytics"}
            </span>
          </footer>
        </main>
      </div>
      <dialog
        ref={dialog}
        aria-labelledby="detail-heading"
        className="detail-dialog"
        onCancel={() => setSelected(null)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setSelected(null);
        }}
      >
        <div className="detail-shell">
          <header>
            <div>
              <span className="eyebrow">
                {selected?.kind !== "observation"
                  ? selected?.kind === "satellite" ? "SATELLITE HISTORY" : "DEVICE HISTORY"
                  : "SOURCE EVIDENCE"}
              </span>
              <h2 id="detail-heading">
                {selected?.kind !== "observation"
                  ? "Observed over time"
                  : `Observation #${selected?.value || ""}`}
              </h2>
            </div>
            <button
              className="icon-button"
              aria-label="Close details"
              onClick={() => setSelected(null)}
            >
              <X size={21} />
            </button>
          </header>
          <div className="detail-body">
            {detailError ? (
              <p role="alert">{detailError}</p>
            ) : !detail ? (
              <p>Loading local history…</p>
            ) : "satellite" in detail ? (
              <>
                <h3>{detail.satellite.name || "Unnamed satellite"}</h3>
                <p className="mono">{detail.satellite.mac} · {detail.satellite.ip || "Unknown IP"}</p>
                <div className="device-connection-summary">
                  <Badge tone={satellitesStale ? "warning" : detail.satellite.present ? "positive" : "neutral"}>{satellitesStale ? "Unknown presence" : detail.satellite.present ? "Listed by Orbi" : "Not in latest list"}</Badge>
                  <ConnectionTag value={detail.satellite.connection} /><span className="metadata">Last observed {relative(detail.satellite.last_seen)}</span>
                </div>
                <dl className="config-values">
                  <div><dt>Model</dt><dd>{detail.satellite.model || "Unknown"}</dd></div>
                  <div><dt>Satellite firmware</dt><dd>{detail.satellite.firmware || "Unknown"}</dd></div>
                  <div><dt>Backhaul · last report</dt><dd>{detail.satellite.backhaul_status === "good" ? "Good" : "Unknown"}</dd></div>
                  <div><dt>Parent MAC</dt><dd className="mono">{detail.satellite.parent_mac || "Unknown"}</dd></div>
                  <div><dt>Hops</dt><dd>{detail.satellite.hops ?? "Unknown"}</dd></div>
                  <div><dt>Signal · reported value</dt><dd>{detail.satellite.signal_value ?? "Unknown"}</dd></div>
                </dl>
                <p className="metadata">Signal units and thresholds have not been verified, so this value is not graded or labeled dBm. Parent and hops describe Orbi’s reported topology.</p>
                <EvidenceButton id={detail.satellite.observation_id} onOpen={id => setSelected({kind: "observation", value: String(id), deviceMac: detail.satellite.mac})}>View satellite evidence</EvidenceButton>
                <section className="satellite-attached" aria-label="Devices attached to this satellite"><h4>Attached devices</h4>
                  <p className="metadata">{topologyError || !topology || topology.stale || topology.nodes.find(n => n.id === detail.satellite.mac)?.stale ? "Current attachment is unknown; showing retained matches." : "Matched to this satellite’s MAC in the latest device report."}</p>
                  <AttachedClients clients={topology?.nodes.find(n => n.id === detail.satellite.mac)?.devices || []} onOpen={mac => setSelected({kind: "device", value: mac})} />
                  {!topology?.nodes.find(n => n.id === detail.satellite.mac)?.devices.length && <p className="metadata">No matching device assignments available.</p>}
                </section>
                <ConnectionHistory history={detail.connection_history} hours={historyHours} onHours={setHistoryHours} onOpen={id => setSelected({kind: "observation", value: String(id), deviceMac: detail.satellite.mac})} />
                <p className="metadata">First observed {fullDate(detail.satellite.first_seen)}. History starts when satellite collection was enabled and follows the configured retention period.</p>
              </>
            ) : "samples" in detail ? (
              <>
                <h3>
                  {detail.device.nickname ||
                    detail.device.name ||
                    "Unnamed device"}
                </h3>
                <p>
                  Router name:{" "}
                  <strong>{detail.device.name || "Unnamed device"}</strong>
                </p>
                <p className="mono">
                  {detail.device.mac} · {detail.device.ip || "Unknown IP"}
                </p>
                <div className="device-connection-summary">
                  <Badge tone={devices?.stale || error ? "warning" : detail.device.present ? "positive" : "neutral"}>
                    {devices?.stale || error ? "Unknown presence" : detail.device.present ? "Listed by Orbi" : "Not in latest list"}
                  </Badge>
                  <ConnectionTag value={detail.device.connection} />
                  <span className="metadata">Last observed {relative(detail.device.last_seen)}</span>
                </div>
                <section className="device-report-context" aria-label="Latest device report">
                  <p className="metadata">{devices?.observation ? `Latest router list collected ${fullDate(devices.observation.at)}. ` : "No device report available. "}
                    {devices?.stale || error ? "That report is stale; current presence is unknown." : detail.device.present ? "This MAC appears in that list." : "This MAC does not appear in that list. Last observed is the last time it did, not the last collection time."}</p>
                  <p><strong>Connected to: </strong>{associationFor(detail.device.mac)?.state === "reported" && !devices?.stale && !error ? associationFor(detail.device.mac)?.node_name : "Unknown"}</p>
                  {associationFor(detail.device.mac)?.node_mac && <p className="metadata mono">Reported node MAC: {associationFor(detail.device.mac)?.node_mac}</p>}
                  <EvidenceButton id={devices?.observation?.id ?? null} onOpen={id => setSelected({kind: "observation", value: String(id), deviceMac: detail.device.mac})}>View latest device report</EvidenceButton>
                </section>
                <ConnectionHistory history={detail.connection_history} hours={historyHours} onHours={setHistoryHours} onOpen={openEvidence} />
                <section className="device-router-events" aria-label="Router events for this device">
                  <h4>Router events for this device</h4>
                  <p className="metadata">Last {historyHours === 168 ? "7 days" : `${historyHours} hours`} · linked by the MAC in the report. IP-only messages are not guessed.</p>
                  {deviceEvents?.stale && <p className="metadata" role="status">Log collection is stale; recent activity may be missing.</p>}
                  {deviceEvents?.search_truncated && <p className="metadata" role="status">Only the 10,000 most recently collected events were checked. Narrow the period for older matches.</p>}
                  {deviceEventsError ? <p role="alert">{deviceEventsError}</p> : deviceEvents?.items.length ? <>
                    {deviceEvents.items.map(e => <div className="device-router-event" key={e.id}>
                      <strong>{e.interpretation?.title || eventLabel(e.kind)}</strong>
                      {e.change && <p className="mono">{e.change.previous_ip} → {e.change.ip}</p>}
                      <span className="metadata">{e.event_at ? date(new Date(e.event_at).getTime() / 1000) : `Collected ${date(e.observed_at)}`}</span>
                      <EvidenceButton id={e.observation_id} onOpen={openEvidence}>View report</EvidenceButton>
                    </div>)}
                    <button className="text-button" onClick={() => { setEventDevice(detail.device.mac); setEventKind(""); setQuery(""); setEventOffset(0); setEventHours(historyHours); setSelected(null); navigate("Events"); }}>All events for this device <ChevronRight size={14} /></button>
                  </> : <p className="metadata">{deviceEvents ? "No retained router events linked to this MAC in this window." : "Loading local events…"}</p>}
                </section>
                <section className="router-identification" aria-label="Router identification">
                  <div className="identification-heading">
                    <h4>Router identification</h4>
                    <Badge>Reported by Orbi</Badge>
                  </div>
                  <dl className="config-values">
                    <div><dt>Model</dt><dd>{detail.device.device_model || "Unknown"}{detail.device.model_user_set === 1 && <small>Edited in Orbi</small>}</dd></div>
                    <div><dt>Device type</dt><dd>{detail.device.device_type || "Unknown"}{detail.device.type_user_set === 1 && <small>Edited in Orbi</small>}</dd></div>
                    <div><dt>Brand</dt><dd>{detail.device.device_brand || "Unknown"}</dd></div>
                  </dl>
                  <p className="metadata">
                    Orbi’s labels can be inferred or edited. They help identify a device but don’t confirm its exact hardware.
                    {detail.device.details_observed_at != null && <> Last reported {relative(detail.device.details_observed_at)}.</>}
                  </p>
                  <EvidenceButton id={detail.device.details_observation_id} onOpen={(id) => setSelected({ kind: "observation", value: String(id), deviceMac: detail.device.mac.toUpperCase() })}>View identification evidence</EvidenceButton>
                </section>
                <NicknameEditor
                  key={detail.device.mac}
                  device={detail.device}
                  onSaved={(updated) => {
                    setDetail((current) =>
                      current &&
                      "samples" in current &&
                      current.device.mac === updated.mac
                        ? { ...current, device: updated }
                        : current,
                    );
                    setDevices((current) =>
                      current
                        ? {
                            ...current,
                            items: current.items.map((device) =>
                              device.mac === updated.mac ? updated : device,
                            ),
                          }
                        : current,
                    );
                    setRefresh((value) => value + 1);
                  }}
                />
                <p>
                  First observed {fullDate(detail.device.first_seen)}. MAC
                  randomization can produce multiple identities.
                </p>
                <details className="raw-history"><summary>Browse individual snapshots ({detail.samples.length})</summary>
                <div className="history-list">
                  {detail.samples.map((s) => (
                    <div key={s.id}>
                      <div>
                        <Badge tone={s.device ? "positive" : "neutral"}>
                          {s.device ? "Present" : "Not in snapshot"}
                        </Badge>
                        <span>{fullDate(s.at)}</span>
                      </div>
                      <p>
                        {s.device
                          ? `${known(s.device.name)} · ${known(s.device.ip)} · ${known(s.device.connection)}`
                          : "Absent from this complete device list; not proof of a disconnect."}
                      </p>
                      <EvidenceButton id={s.id} onOpen={openEvidence} />
                    </div>
                  ))}
                </div>
                <p className="metadata">
                  Latest {detail.samples.length} snapshots, up to 200.
                  Historical presence is limited by retention.
                </p>
                </details>
              </>
            ) : (
              <>
                <div className="evidence-meta">
                  <Badge tone={detail.demo ? "warning" : "neutral"}>
                    {detail.demo ? "SIMULATED FIXTURE" : detail.source}
                  </Badge>
                  <span>{fullDate(detail.at)}</span>
                </div>
                <dl className="config-values">
                  <div>
                    <dt>Kind</dt>
                    <dd>{detail.kind}</dd>
                  </div>
                  <div>
                    <dt>Firmware at collection</dt>
                    <dd>{detail.firmware || "Unknown"}</dd>
                  </div>
                </dl>
                <p>
                  Normalized, selected fields retained by the collector. No raw
                  configuration, credentials or session headers are stored.
                </p>
                {selected?.deviceMac ? <>
                  <p className="metadata">Device: {selected.deviceMac}</p>
                  {evidenceDevice ? <pre>{JSON.stringify(evidenceDevice, null, 2)}</pre>
                    : <p role="status">This device was not found in the retained observation.</p>}
                </> : <pre>{JSON.stringify(detail.data, null, 2)}</pre>}
              </>
            )}
          </div>
        </div>
      </dialog>
    </div>
  );
}
function Stat({
  icon: Icon,
  label: name,
  value,
  detail,
  action,
}: {
  icon: LucideIcon;
  label: string;
  value: string;
  detail: string;
  action: () => void;
}) {
  return (
    <button className="stat-card" onClick={action}>
      <div className="row">
        <span className="eyebrow">{name}</span>
        <Icon size={19} strokeWidth={1.6} />
      </div>
      <strong>{value}</strong>
      <span className="stat-detail">{detail}</span>
    </button>
  );
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
