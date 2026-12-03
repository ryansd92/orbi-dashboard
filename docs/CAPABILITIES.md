# Capability assessment — RBR40 / V2.7.6.6

Assessment date: December 2, 2026. **Live SOAP login and the two default reads now succeed.** Using `www.orbilogin.net:443`, TLS 1.2 negotiated and the leaf certificate matched the fingerprint independently supplied from Firefox. Keychain reads succeed without prompting. The first successful pass stored model RBR40, firmware V2.7.6.6 and 14 attached devices as non-demo SOAP observations. Exact UI comparisons have not yet been recorded, so these capabilities remain `supported_unverified`. The private-IP endpoint remains unreachable. No scans, broad method sweep, settings changes, log clearing, reboot, firmware checks/updates or speed tests were performed.

The user reports that interactive Firefox can open `https://www.orbilogin.net/`, Chrome/Brave reports `ERR_SSL_KEY_USAGE_INCOMPATIBLE`, and Advanced → Administration → Logs is accessible. Reported enabled log categories: admin-interface connections, known DoS/port scans, port forwarding/triggering. These are **user-reported UI capabilities**, not verified collector capabilities. Traffic Meter state and router timezone are unknown.

## Matrix

| Capability | Physical-router result | Implemented path | Schedule / limitation |
| --- | --- | --- | --- |
| Authentication | SOAP v2 login succeeded; HTTP Basic root/index reads also succeeded | Explicit SOAP v2 `DeviceConfig:SOAPLogin`, optional selected v1 `ParentalControl:Authenticate` | No automatic version/port sweep. Password read from the dedicated Keychain entry; mandatory certificate pin for the hostname. |
| Model / firmware | Live RBR40 / V2.7.6.6 parsed; exact UI comparison pending | `DeviceInfo:GetInfo` | Default, 120s. Retains only model and firmware, discards serial and unrelated fields. |
| Attached devices | Basic and extended reads succeed; extended snapshot contained 15 devices. Sonos model/type/name matched the supplied Orbi screenshot; whole-list UI comparison pending. | `DeviceInfo:GetAttachDevice` or explicitly selected `GetAttachDevice2` | 120s. Extended read adds model/type/brand and edit flags. Classifications are Orbi-reported; link rate is not throughput. |
| WAN state | Untested | `WANIPConnection:GetInfo` | Opt-in, 120s. Connection-state allowlist only; no external ping. |
| Internet reachability | Verified live: both targets replied on 2026-12-03 | Collector ICMP to `1.1.1.1` and `8.8.8.8` | Separate opt-in, 60s; IPv4 only. Three consecutive missed rounds before warning; stale/errors are unknown. Does not verify Orbi WAN state, DNS, IPv6, or website availability. |
| Uptime | Untested | `DeviceInfo:GetSysUpTime` | Opt-in, 120s. Seconds / HH:MM:SS / days format; rejects unfamiliar formats. |
| Router/security logs | SOAP succeeded; all 256 normalized records matched `/FW_log.htm` in memory; newest-first order confirmed | `DeviceInfo:GetSystemLogs`; direct HTTPS UI used for comparison | 60s after local `logs-setup`. AES-256-GCM encrypted messages/snapshots; separate Keychain key required. Plaintext time/category metadata. Finite buffer may lose events; timezone remains unknown. |
| Traffic Meter enabled | Untested | `DeviceConfig:GetTrafficMeterEnabled` | Opt-in, hourly alongside totals. A disabled flag becomes a visible prerequisite, never a setter. |
| Aggregate traffic totals | Untested | `DeviceConfig:GetTrafficMeterStatistics` | Read only after enabled=true. Units remain router-reported/unverified; totals not differentiated into throughput. |
| LAN config | Untested | `LANConfigSecurity:GetInfo` | Opt-in, hourly; only LAN IP, netmask, DHCP enabled. Missing fields mean unknown. |
| Port mappings | Untested possibility; no collector adapter | Potential `WANIPConnection:GetPortMappingInfo` / reviewed admin page | Not invoked. Need captured, sanitized schema and stable mapping keys before adding. Config diff engine can compare explicit mapping lists later. |
| Satellites | Live read succeeds: two RBW30 nodes. MAC/name/IP/parent/band/Good backhaul matched the authenticated Attached Devices data. Firmware and signal values remain reported, not independently verified. | `DeviceInfo:GetAllSatellites`; UI comparison against `/DEV_device_info.htm` | 120s when enabled. Strict selected-field parser, separate inventory and presence history. Code `2` maps to Good only on RBR40/V2.7.6.6. Other codes and signal units remain unknown. |
| Aggregate WAN throughput | Untested possibility; no live counter source | Counter engine and charts implemented; synthetic fixture source only | Need validated cumulative **WAN byte** counters, width/units/epoch and time interval. No traffic derived from Wi-Fi rates or daily/monthly totals. |
| Per-device usage | Excluded from this release; not proven unsupported by hardware | None | Risky QoS bandwidth methods deliberately absent from allowlist. No fictional device traffic. |

No operation is currently classified as **confirmed unsupported by this router**. The runtime makes that claim only for an explicit SOAP Invalid Action fault. Authentication failure, timeout, HTTP 404, schema mismatch, disabled prerequisites and TLS failures are recorded separately. “Excluded” is an implementation policy, not a firmware-support conclusion.

## Research and safety decisions

Reviewed sources (not installed as full router-control dependencies):

- [pynetgear README](https://github.com/MatMaul/pynetgear): reverse-engineered Genie SOAP; distinguishes basic and heavier `GetAttachDevice2`; Traffic Meter depends on its UI setting.
- [pynetgear source at d9b3414](https://github.com/MatMaul/pynetgear/tree/d9b34149b110cd91fbccc5fff7a285a1221af5dd): service/action names, basic device record layout, SOAP auth variants and traffic-stat parsing.
- [netgear.js source at d86c47f](https://github.com/gruijter/netgear.js/blob/d86c47f520e89df6f9c38a13be28988d79fe0857/netgear.js): explicit warning that `GetCurrentDeviceBandwidth` crashed the R8000 SOAP server and required a router restart. This is evidence of risk on another model, **not proof that RBR40 will crash**; it is sufficient to exclude those probes.
- [netgear.js SOAP action definitions](https://github.com/gruijter/netgear.js/blob/d86c47f520e89df6f9c38a13be28988d79fe0857/lib/soapcalls.js) and [original capture discussion](https://github.com/MatMaul/pynetgear/issues/20): read operation candidates. Getters are not automatically safe; some upstream getters use configuration sessions. This implementation never invokes configuration-session methods.

Reviewed the upstream `GetAttachDevice2` implementation: it issues a single read without a configuration session. A bounded call succeeded on this RBR40/V2.7.6.6 and matched the supplied Sonos screenshot, so it is now an explicit selectable adapter. Its Upload/Download fields are discarded because their units and semantics are unverified. No firmware-specific safety guarantee follows from those projects. Optional reads require incremental testing against this actual router. Broad support enumeration, QoS probes, DNS tests, firmware update checks, config backups, wireless-key getters, `ConfigurationStarted/Finished`, all setters, and all mutation operations are deliberately omitted.

## Local verification sequence

1. Provision credentials locally; establish LAN reachability and an independently verified certificate pin. Do not store credentials in URLs, shell arguments, frontend environment variables or browser localStorage.
2. Run `orbi collect --once` with only `info` and `devices`. Review the capability matrix and durations. Compare model/firmware and device MAC/IP/name/count with the authenticated UI.
3. Record an exact normalized manual UI comparison using `orbi verify`. Re-read if the UI/collector snapshot times differ; devices may join/leave between reads.
4. Add one optional capability at a time, run one pass, check that the UI still responds normally, compare values, and stop probing an unexpected result. Keep polling defaults until measured duration and stability justify a longer interval. The current minimum intervals intentionally prevent faster polling.
5. If SOAP logs fail, inspect the authenticated Logs frame's display requests locally. Retain only selected log text or sanitized example fields; never export HARs or full router configurations. Prefer direct HTTP. Use the isolated Firefox adapter if rendering is necessary and a private-IP endpoint works. It cannot enforce hostname certificate pinning and refuses hostname targets. Form-login and query-token-dependent pages need further local work.

### Runtime evidence states

- `untested`: no operation has yielded evidence.
- `supported_unverified`: response parsed; a complete normalized UI comparison has not been recorded. Selected fields may have been compared, as documented in the matrix.
- `verified`: exact manual normalized UI comparison recorded for this firmware.
- `unsupported`: explicit Invalid Action fault.
- `prerequisite`: e.g. Traffic Meter already disabled.
- `error`: last read failed; retains historical observation without treating it as current.
- `excluded`: intentionally no adapter/probe.
- `simulated`: fixture database only. Never live verification.

A failure clears current verification status. Firmware changes invalidate all verified capabilities. Freshness is separate from support: historically verified data can still be stale.

## Sample normalized schemas (all examples synthetic)

An observation has `id`, `at` (UTC Unix seconds), `kind`, `source` (`soap`, `http`, `firefox`, `fixture`, `collector` or `manual_ui_comparison`), nullable `firmware`, `demo`, and selected `data`.

```json
{
  "kind": "devices",
  "source": "fixture",
  "firmware": "V2.7.6.6",
  "demo": 1,
  "data": {
    "complete": true,
    "devices": [{
      "mac": "02:00:00:00:01:01",
      "ip": "172.16.4.20",
      "name": "Fixture laptop",
      "connection": "5GHz",
      "link_rate_mbps": 866,
      "locally_administered_mac": true,
      "connected_orbi_mac": "02:00:00:00:01:02",
      "router_details": {"model": "Example laptop", "type": "Computer", "brand": "Example", "name_user_set": false, "model_user_set": false, "type_user_set": false}
    }]
  }
}
```

```json
{
  "kind": "logs",
  "data": {
    "records": [{
      "message": "[Admin login] from source 172.16.4.20, Wednesday, December 02, 2026 09:01:00",
      "kind": "admin_connection",
      "event_at": "2026-12-02T14:01:00+00:00",
      "time_quality": "router_local_time"
    }],
    "epoch": null,
    "deduplication": "initial",
    "new_events": 1
  }
}
```

```json
{
  "kind": "config",
  "data": {"lan_ip": "172.16.4.1", "lan_subnet": "255.255.252.0", "dhcp_enabled": true}
}
```

```json
{
  "kind": "traffic",
  "data": {
    "totals": {"today_upload": null, "today_download": 1234.5, "month_upload": null, "month_download": 5000.5},
    "unit": "router-reported units (unverified)",
    "throughput": null
  }
}
```

Traffic values remain conservative even after an exact UI-value comparison; unit conversion into bytes is intentionally not implemented. Disabled/empty meter output never turns into zero. Cumulative counter schemas, available only to fixtures today, contain RX/TX bytes, a boot epoch, and nullable rates with reasons such as `first_sample`, `counter_reset`, `sample_gap`, `unknown_or_changed_epoch`, or `valid`.

## Log identity and unavoidable ambiguity

Snapshots normalize into oldest-first records. The collector matches the longest suffix of the prior snapshot with the prefix of the current snapshot. It preserves duplicate occurrences **within** snapshots and additional identical records beyond the overlap. It does not hash each message into a globally unique event (which would discard distinct repetitions).

If a full buffer rotates identical entries with identical timestamps/content, two snapshots may be indistinguishable. No collector can recover unique IDs the router did not expose. Identical snapshots explicitly store `identical_snapshot_ambiguous`; no fabricated extra event is added. No overlap stores `no_overlap_possible_gap`. Reboot epochs separate overlap histories when uptime is available. Without uptime, resets and repeated timestamps can be ambiguous. Event-time fields are unknown when timezone/format/DST cannot be trusted; collection time is always retained. New disconnect batches are described as newly **observed**, not as a confirmed real-time rate.


## Selective log retention and additional configuration coverage

The collector now retains DHCP address **changes**, suppressing initial leases and same-address renewals. An encrypted lease baseline and ordered keyed fingerprints preserve collection continuity without storing routine messages or repeated full buffers. The event journal links explicit MACs to devices and nicknames; IP-only messages remain unassigned. Category counts and the activity chart describe retained events by collection time, not all network activity. Historical cleanup is explicit (`orbi logs-cleanup --confirm`) and requires a stopped collector. See README for the restart sequence.

Additional router-settings candidates, current gaps and validation order are recorded in [CONFIGURATION_COVERAGE.md](CONFIGURATION_COVERAGE.md). That assessment is not evidence that those fields are supported on this firmware.

## Satellite collection and direct UI data

Reviewed the direct `GetAllSatellites` implementations in [pynetgear](https://github.com/MatMaul/pynetgear/blob/master/pynetgear/router.py) and [netgear.js](https://github.com/gruijter/netgear.js/blob/master/netgear.js) before one bounded getter. They do not wrap this getter in a configuration session; netgear.js labels its support experimental. No blanket safety claim is inferred from upstream. The actual RBR40/V2.7.6.6 returned `CurrentSatellites` with flat `satellite` entries.

Followed the existing page references `/basic.js` → `/DEV_device.htm` → `/DEV_show_device.htm`. Its read-only XHR gets `/DEV_device_info.htm`, whose `device = [...]` assignment contains JSON. The comparison decodes only that JSON array in memory; it does not evaluate JavaScript or retain the full response. An initial direct page read after SOAP authentication failed; a fresh Basic-authenticated `/index.htm` read followed by the data page succeeded. Scheduled collection uses only SOAP and does not depend on these UI reads.

For both real satellites, MAC, name, IP, parent MAC, normalized 5 GHz band, and Good backhaul matched the UI. The SOAP code was `2` for both UI Good entries. One UI model label was generic “Netgear,” so the SOAP hardware model and satellite firmware are displayed as reported values. UI firmware, signal units/thresholds, non-Good numeric status codes, physical disconnect behavior, and long-running stability remain unverified. Client-to-node assignment has since been compared with the UI as described below. No satellite uptime field has been established. Serial numbers, LED settings, AVS fields, and unselected data are discarded.

The normalized schema below is synthetic:

```json
{
  "complete": true,
  "adapter": "GetAllSatellites",
  "satellites": [{
    "mac": "02:00:00:00:01:01", "ip": "172.16.4.2", "name": "Upstairs landing",
    "model": "RBW30", "firmware": "V2.6.2.6", "connection": "5GHz",
    "parent_mac": "02:00:00:00:01:00", "hops": 1,
    "backhaul_status": "good", "backhaul_status_code": "2",
    "signal_value": -68, "signal_unit": null
  }]
}
```

Each snapshot carries collection time, source and **router** firmware; the nested node carries **satellite** firmware. MAC-keyed satellite inventory preserves first/last observation times separately from client devices and Telegram client alerts. A valid empty list marks previously listed nodes absent; failed or malformed reads preserve their last report. Presence history carries a report forward for at most 2.5 polling intervals before showing unknown. It is not a continuous connectivity test. Evidence opened from a satellite selects just that MAC's object.

These APIs expose router-generated data, not its filesystem. NETGEAR [documents a configuration file](https://kb.netgear.com/000062082/How-do-I-restore-backed-up-configuration-settings-on-my-Orbi-WiFi-System) for RBR40 settings. Its [Orbi manual](https://www.downloads.netgear.com/files/GDC/RBK50/Orbi_UM_EN.pdf), pages 55 and 107, describes a bounded log buffer in router memory and configuration-file backup. Neither establishes that all telemetry lives in one database or in plain-text files. This investigation has not established exact internal paths/formats or a supported filesystem access method; no shell, debug service, or configuration export was enabled.


## Device connection points

The already collected `GetAttachDevice2` response includes `ConnAPMAC`, also used by the reviewed pynetgear adapter. The parser now retains that one extra field as `connected_orbi_mac`; malformed, zero and multicast values normalize to null. No additional SOAP method, settings operation or scheduled UI read was added.

A bounded live comparison on December 2 matched all 13 device MAC/connection-point MAC pairs against `/DEV_device_info.htm` (`mac` / `conn_orbi_mac`). Seven reported the router and six reported the upstairs satellite; the other satellite had zero matching clients in that complete report. That is a snapshot, not a durable connection claim. The UI's Orbi Router MAC also exactly matched the common `ParentMac` of both satellites reporting `Hop=1`. Router identity inference is restricted to that reviewed RBR40/V2.7.6.6 schema; conflicting, missing, self-referencing or deeper-hop-only parents do not identify a router. Client MACs with unrecognized parents never default to the router.

`/api/topology` reads clients, node snapshots and nicknames within one SQLite transaction. Node data must be fresh, within 2.5 status intervals of the device snapshot and have matching router firmware. It returns node groups, nullable complete counts, unresolved clients, and per-client observation/evidence references. Historical device snapshots retain the connection-point MAC, so a later roam does not rewrite earlier evidence. The UI shows a connection-point column/filter, grouped clients under Satellites, and attached clients in each satellite detail. Missing/old data stays unknown; no zero is claimed for an unmeasured or partially resolved group. Wired attachment identifies an Orbi node, not an Ethernet port or downstream switch.

## Public firmware and support checks

**Verified public integration (2026-12-02):** NETGEAR's public `getProductDetailSection` guest read succeeds via direct validated HTTPS for RBR40 and RBW30. Their latest-marked releases are V2.7.6.6 and V2.6.2.6 respectively, both marked end of service. Installed values come from existing Orbi info/satellite observations. This is separate from router capability probing: router firmware-update/check actions remain excluded. Other hardware models and long-running scheduling remain unverified. Strict schema failures stay unknown, not unsupported. [Sample schema, evidence, privacy and collection limits](FIRMWARE.md).
