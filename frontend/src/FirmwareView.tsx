import { ExternalLink, Radio, Router, ShieldAlert } from "lucide-react";

type Catalog = {
  checked_at: number | null; attempted_at: number; next_attempt_at: number; error: string | null;
  observation_id: number | null;
  data: { latest_version: string; support_status: string; source_url: string; release_notes_url: string | null } | null;
};
export type FirmwareStatus = {
  enabled: boolean; mode: string; interval: number;
  items: { id: string; name: string; kind: string; model: string | null; installed_version: string | null;
    observed_at: number; observation_id: number | null; installed_stale: boolean;
    catalog: Catalog | null; catalog_stale: boolean; comparison: string; reason: string | null }[];
};
const date = (at: number | null | undefined) => at == null ? "Not yet checked" : new Date(at * 1000).toLocaleString();
const labels: Record<string, string> = { matches_latest: "Matches latest release", update_available: "Newer release available", newer_than_listed: "Newer than published listing", unknown: "Version check unknown" };

export function FirmwareView({ status, error, openEvidence }: {
  status: FirmwareStatus | null; error: string; openEvidence: (id: number, mac?: string) => void;
}) {
  const ended = status?.items.filter(n => n.catalog?.data?.support_status === "end_of_service") || [];
  return <div className="firmware-content">
    {error && <div className="notice warning" role="status">{error}</div>}
    {ended.length > 0 && <div className="firmware-support-notice">
      <ShieldAlert size={26} aria-hidden="true" />
      <div><h3>Security support has ended.</h3>
        <p>NETGEAR has marked {ended.length} of your units as end of service. Its listing says no additional firmware updates are planned. Having the latest release does not mean a device still receives security updates.</p>
        {ended.some(n => n.catalog_stale) && <p><strong>Support information below is from an earlier successful check; the latest check is unavailable or stale.</strong></p>}
        <a href="https://www.netgear.com/about/eos/" target="_blank" rel="noreferrer">NETGEAR’s support policy <ExternalLink size={12} /></a>
      </div>
    </div>}
    <div className="firmware-schedule"><span className="eyebrow">PUBLISHED RELEASES</span>
      <p>{status?.mode === "demo" ? "Simulated catalog and devices. No public requests." : status?.enabled ? `Checked by your collector every ${status.interval / 86400} day${status.interval === 86400 ? "" : "s"}. Only the hardware model is sent to NETGEAR; network inventory and credentials stay local.` : "Public catalog checks are disabled. Enable firmware_checks_enabled in your local settings and restart the collector."}</p>
      <p>Checks compare versions only. They do not install firmware, assess every vulnerability, or contact the router’s update service.</p>
    </div>
    {!status?.items.length && <div className="empty"><Router size={30} /><h3>No firmware observations yet</h3><p>Router and satellite models appear after successful collection.</p></div>}
    <div className="firmware-grid">{status?.items.map(node => {
      const catalog = node.catalog, data = catalog?.data;
      const Icon = node.kind === "router" ? Router : Radio;
      return <article className="firmware-card" key={node.id}>
        <header><span className="satellite-icon"><Icon size={23} /></span><span className="eyebrow">{node.kind}</span></header>
        <h3>{node.name}</h3><p className="metadata">{node.model || "Unknown model"}</p>
        <div className="firmware-versions"><div><span>Installed · Orbi report</span><strong>{node.installed_version || "Unknown"}</strong>{node.installed_stale && <small>Stale / absent</small>}</div>
          <div><span>{node.catalog_stale && data ? "Last known published" : "Latest published"}</span><strong>{data?.latest_version || "Unknown"}</strong></div></div>
        <span className={`badge ${node.comparison === "update_available" ? "warning" : ""}`}>{labels[node.comparison]}</span>
        {node.reason && <p className="metadata">{node.reason}</p>}
        <div className={`firmware-support ${data?.support_status === "end_of_service" ? "ended" : ""}`}>
          <span>Vendor support{node.catalog_stale && data ? " · last known" : ""}</span>
          <strong>{data?.support_status === "end_of_service" ? "End of service" : data?.support_status === "not_marked_eos" ? "Not marked end of service" : "Unknown"}</strong>
          {data?.support_status === "end_of_service" && <small>No further firmware updates planned</small>}
        </div>
        <dl className="firmware-dates"><div><dt>Installed version observed</dt><dd>{date(node.observed_at)}</dd></div>
          <div><dt>Catalog last verified</dt><dd>{date(catalog?.checked_at)}</dd></div>
          {catalog?.error && <><div><dt>Last attempt</dt><dd>{date(catalog.attempted_at)}</dd></div><div><dt>Check failed</dt><dd>{catalog.error.replaceAll("_", " ")}</dd></div></>}
          {status.enabled && catalog && <div><dt>{catalog.error ? "Retry after" : "Next check due"}</dt><dd>{date(catalog.next_attempt_at)}</dd></div>}
        </dl>
        <footer>
          {node.observation_id != null && <button className="text-button" onClick={() => openEvidence(node.observation_id!, node.kind === "satellite" ? node.id : undefined)}>Installed-version evidence</button>}
          {catalog?.observation_id != null && <button className="text-button" onClick={() => openEvidence(catalog.observation_id!)}>Catalog evidence</button>}
          {data && <a href={data.source_url} target="_blank" rel="noreferrer">NETGEAR listing <ExternalLink size={12} /></a>}
          {data?.release_notes_url && <a href={data.release_notes_url} target="_blank" rel="noreferrer">Release notes <ExternalLink size={12} /></a>}
        </footer>
      </article>;
    })}</div>
  </div>;
}
