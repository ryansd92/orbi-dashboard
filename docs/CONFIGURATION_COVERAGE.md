# Router configuration coverage

Assessment: December 2, 2026, RBR40 / V2.7.6.6. The aim is a read-only settings inventory with evidence and changes over time. We cannot yet claim parity with the Orbi interface. No additional live probes or local collection settings were changed during this assessment: the user-managed collector was running, and independent probes must respect its exclusive lock.

## What exists today

Model/firmware, attached-device details and logs have yielded live data. Logs matched the authenticated Logs page. The selected LAN configuration adapter is implemented but **untested on this router and not enabled locally**. WAN state, uptime and Traffic Meter are also implemented optional reads with no live validation yet. A device's Orbi classification is not proof of its actual hardware model.

## Recommended coverage, in order

This table is an implementation/validation proposal, not a list of verified firmware features.

| Area | Useful fields | Next validation step |
| --- | --- | --- |
| LAN / DHCP | Router IP, subnet, DHCP enabled; then pool range and reservations | First validate the existing `LANConfigSecurity:GetInfo` adapter against LAN Setup. Add only fields actually present. Review the display page for reservations if SOAP omits them. |
| Internet / WAN | State, address, gateway, DNS, connection type, MTU | Validate existing WAN state read. Inspect its response fields in memory, normalize selected values and compare to Internet/Router Status. |
| Router clock | Display timezone, DST policy, NTP status | Confirm the UI setting before interpreting event instants. A UTC offset alone is insufficient to infer an IANA timezone or DST rules. |
| Wireless | Enabled bands, network names, channels, security mode, guest access/isolation | Review each displayed field's request. Test channel reads separately; collect no passwords or keys. |
| Port access | Static forwarding/triggering rules; separately UPnP active mappings | Review returned schema and completeness. A log about forwarding traffic is not a rule change. Distinguish persistent rules from temporary leases. |
| Mesh | Satellites, parent attachment, backhaul state/band, firmware | Implemented via reviewed `GetAllSatellites`. Two real nodes collected; identity, parent, band and Good status compared with Attached Devices. Client connection-point MACs now come from GetAttachDevice2 and all 13 assignments matched the UI. Signal units and other status codes remain unverified. See CAPABILITIES.md. |
| Operating mode / security | Router/AP mode, access-control state, remote-management state, IPv6 settings | Prefer individually reviewed display requests when no established read exists. Observe these settings without changing them. |
| Traffic Meter | Enabled state, quota/reset settings, daily/monthly totals | Check the existing prerequisite first. Disabled means unavailable; never enable it automatically. Confirm units independently before charting usage. |

## Upstream evidence and exclusions

The reviewed [netgear.js implementation](https://github.com/gruijter/netgear.js/blob/d86c47f520e89df6f9c38a13be28988d79fe0857/netgear.js) sends direct requests for LAN/WAN information, channel information and port mappings. Its Smart Connect and parental-control getters use configuration sessions, so those wrappers are unsuitable for our read-only policy. The bandwidth getter carries an R8000 SOAP-crash warning; it remains excluded. These observations do not establish RBR40 compatibility.

The [SOAP action definitions](https://github.com/gruijter/netgear.js/blob/d86c47f520e89df6f9c38a13be28988d79fe0857/lib/soapcalls.js) include timezone and NTP candidates, but names alone establish neither response shape nor safety. Wireless-key getters, setters, configuration sessions, backups, firmware checks and speed-test actions remain outside our allowlist. We will not enumerate every available method.

## How to add a settings area

1. With the scheduled collector stopped, take its lock and make one bounded, pinned read. Follow display paths observed in the authenticated UI; do not guess CGI actions or submit forms.
2. Parse only the chosen non-secret fields in memory. No raw page, response, input inventory or configuration dump is retained. Unsupported and absent fields stay unknown.
3. Compare the normalized values to the UI at approximately the same time. Record source, firmware, timestamp and exact coverage. Build synthetic parser fixtures and failure tests before enabling hourly collection.
4. Store settings by area. One failing area must not erase another area's baseline. Compare only fields successfully observed in both samples. Treat an empty rule list as removal only when the response proves the list is complete.
5. Present grouped cards with freshness and evidence, plus before/after changes. Add stable mapping identities before diffing rule lists; ordering alone must not create changes.

Configuration currently uses selected plaintext fields in the private SQLite database. Broader fields such as SSIDs, reservations and rule destinations reveal more about the home network. Before retaining those, extend authenticated encryption to the settings payload and its before/after findings; keep only category/time/health metadata indexable. Router credentials and Wi-Fi keys should never be collected for this view.

Example future area envelope (synthetic proposal, not a current API contract):

```json
{
  "area": "lan",
  "source": "soap",
  "firmware": "V2.7.6.6",
  "coverage": {"dhcp_pool": "unverified", "reservations": "not_collected"},
  "values": {"lan_ip": "172.16.4.1", "lan_subnet": "255.255.252.0", "dhcp_enabled": true}
}
```
