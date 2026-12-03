# Orbi Observer

A local, read-only monitoring dashboard for a NETGEAR Orbi RBR40. Python/FastAPI, SQLite and React/TypeScript. The collector is a separate process: closing the dashboard or ending a Codex session does not stop an installed collector service.

**Current live status:** SOAP login, model/firmware and attached-device collection now succeed against the physical router using `https://www.orbilogin.net:443` with an independently verified certificate pin and a Keychain password. The first successful pass read **RBR40 / V2.7.6.6 and 14 attached devices**. The private-IP endpoint was unreachable; keep HTTPS enabled and use the pinned hostname for this setup. Basic-authenticated root/index web reads also succeed. Encrypted SOAP log collection also succeeds and its records matched the authenticated Logs page. Satellite collection also succeeds for two RBW30 nodes, with identity and backhaul fields compared against the Attached Devices data. Other optional telemetry remains unverified. See the [capability assessment](docs/CAPABILITIES.md).

## Quick start

Python 3.11+ and Node 20.19+ (tested here with Python 3.13 and Node 24). Run from this checkout:

```bash
cd ~/github/orbi-dashboard
make setup
make demo
```

Open **http://127.0.0.1:5178**. Demo mode uses an isolated `.local/demo.sqlite3`, is explicitly labeled, ignores live credentials, and never starts a router collector. Fixtures are seeded once; timestamps age normally so stale-state UX can also be tested. `Ctrl-C` stops the development processes.

For live collection on macOS, build the dedicated Keychain helper and provision the password **in your own terminal**:

```bash
make mac-build
.venv/bin/orbi keychain-provision
.venv/bin/orbi credential-authorize
.venv/bin/orbi credential-check
.venv/bin/orbi trust-certificate
```

Provisioning uses a hidden prompt, stores the password in a fixed Orbi-only Keychain item, and creates/updates `config.local.toml` with mode `0600`, `password_source = "keychain"` and an empty password field. Existing configuration values are preserved (comments are regenerated). `credential-authorize` opens a one-time macOS approval for the reader, then confirms access in a separate process with prompts disabled. `credential-check` reports access status only. No secret goes into command-line arguments, environment variables or the configuration file. Use your existing Mac account. The Orbi item grants password-read access to the dedicated native reader; a separate setup executable handles provisioning. See [Keychain setup](docs/KEYCHAIN.md). The build itself does not create a Keychain entry or install a service.

For non-macOS or explicitly chosen local-file storage, `python3 scripts/provision.py` remains available; it refuses to overwrite an existing file. Never pass credentials on command lines or paste them into chat. The frontend cannot read local configuration, and the API never returns credentials or configuration contents.

Copy the router certificate’s SHA-256 fingerprint from your working Firefox session into `trust-certificate`, as described below. Keep the initial allowlist small (`info`, `devices`):

```bash
.venv/bin/orbi collect --once
.venv/bin/orbi capabilities
make dev
```

`make dev` starts the collector, backend (`127.0.0.1:8840`), and Vite (`127.0.0.1:5178`) as separate processes. A missing password or unavailable Keychain item produces a safe error code in collector health with backoff. It does not switch to fake data or a different credential source. Dashboard startup/refresh never reads the router password or triggers a router request. Viewing private logs reads their separate encryption key through its dedicated helper. A failed one-shot collection exits nonzero.

Default scheduled reads are just model/firmware and attached devices. After reviewing the [operation matrix](docs/CAPABILITIES.md), opt into additional reads in the private TOML:

```toml
enabled = ["info", "devices", "satellites", "wan", "uptime", "logs", "traffic", "config"]
```

This list selects eight known read capabilities, not every library method. Optional firmware-specific reads may be rejected or fail schema validation. They stay unverified until compared with the admin UI. Do not use either upstream project's broad compatibility-test command on your router.

## Satellites

The Satellites view shows Orbi-reported node names, IP/MAC addresses, model, satellite firmware, backhaul status/band, parent MAC, hops, first/last observation times, and connection history. Evidence opens only the selected satellite object. Stale readings and gaps are shown as unknown; presence is based on the router's list, not a continuous connectivity test.

Live `GetAllSatellites` collection has succeeded for both RBW30 nodes on this RBR40/V2.7.6.6. Names, MACs, IPs, parent MAC, 5 GHz band and Good backhaul matched the authenticated Attached Devices data. Signal values have no verified units, and satellite firmware has not been independently compared with the UI. Satellite uptime and throughput remain unavailable. See the [detailed assessment and schema](docs/CAPABILITIES.md#satellite-collection-and-direct-ui-data).

Add `"satellites"` to the existing `enabled` list in `config.local.toml`, preserving other entries, then restart `make dev` in your terminal. **This installation has already been enabled following the successful live comparison.** Satellites share `status_interval` (120 seconds by default). Migration 006 runs automatically on startup; inventory is separate from client devices, so satellite collection does not create client Telegram alerts. History begins with collection and uses the existing retention setting. No new credential or router configuration is needed.

The same view now groups attached devices under **Orbi Router** and each satellite, using local nicknames and showing the reported band or wired connection. Devices also has a **Connected to** column and a connection-point filter; satellite details list their attached devices. The existing extended SOAP read supplies `ConnAPMAC`, so there is no additional scheduled router request. All 13 connection-point assignments in the live validation matched the admin interface.

Assignments are joined by node MAC, never by IP address or device name. Missing/unrecognized assignments appear under **Unknown connection point**, and counts remain partial if any device cannot be placed. Stale or mismatched snapshots cannot establish a current assignment. On the reviewed RBR40 firmware, the router identity comes from the common parent of satellites reporting one hop; that parent was independently matched to the UI's Orbi Router MAC. If no unambiguous direct-parent identity is available, router assignments remain unknown.

Device details distinguish **last observed** from the **latest router list collected**, with a link to the current report. A Telegram arrival alert describes an earlier observation and does not guarantee the device remains listed later.

## Telegram device alerts

Optional Telegram alerts notify your paired private chat when a new MAC appears, a known device returns after Orbi reported it absent, or a tracked device disappears from consecutive successful polls. Departure alerts include an estimated connection-duration range, or the observed span when the start is unknown. The scheduled collector handles delivery; no browser or chat session needs to remain open. Departures require two absent polls by default (`telegram_disconnect_after_misses = 2`); failed reads and long gaps do not become disconnects. The first enabled snapshot is a quiet baseline, and failed reads do not count as disconnects.

Create a dedicated bot with [@BotFather](https://t.me/BotFather) using `/newbot`. Build the dedicated reader with `.venv/bin/python scripts/build_telegram_keychain.py` (also included in `make keychain`). Stop `make dev` with Ctrl+C, then run:

```bash
.venv/bin/orbi telegram-setup
.venv/bin/orbi telegram-test
make dev
```

Setup asks for the bot token in a hidden **local terminal** prompt and gives you a one-time message to send to your bot. Never paste the token into chat. By default it is stored in a dedicated macOS Keychain item, readable through `orbi-telegram-keychain`. Approve that reader for that item in the macOS dialog. Gitignored `.local/telegram.json` contains only the chat ID and token-source choice, never the token in Keychain mode. Alerts share device name/nickname, IP, MAC and observation time with Telegram; raw router logs and router credentials stay local. Pending alerts persist and retry with backoff. See [Telegram setup and limits](docs/TELEGRAM.md) for privacy, return thresholds, deployment and recovery. Delivery health appears under Collector or `orbi telegram-status`. Telegram remains disabled until local setup succeeds.

## Private router logs

Live log snapshots and event messages are encrypted **before** SQLite sees them, using AES-256-GCM with fresh random nonces and authenticated database/row contexts. The random 256-bit key is stored in a separate macOS login Keychain item (`local.orbi-observer.log-encryption`, account `logs-v1`). Its dedicated reader can query only that item; the existing router-password helper is unchanged. There is no plaintext collection fallback. Demo fixtures are explicitly simulated and remain plaintext.

Stop `make dev` first, then run these locally:

```bash
.venv/bin/python scripts/build_log_keychain.py
.venv/bin/orbi logs-setup
make dev
```

`logs-setup` generates the key without printing it, prompts for macOS approval of `orbi-log-keychain`, checks that the key can be read without a prompt, and enables the SOAP log reader. Choose **Always Allow** for that reader and that item if offered. Enter the Mac login password only in the macOS dialog. If authorization fails, rerun the same command; it does not replace the key. The setup command requires a local terminal and the collector lock. It changes only local collection settings, not router logging options. The default interval is 60 seconds, with backoff after failures. Restart the server yourself after backend changes; no background restart is needed from the coding agent.

Privacy boundary:

- **Encrypted:** complete normalized log payloads and event messages, including addresses, device names, and message details. Neither the key nor plaintext messages are written to database pages, WAL, diagnostic files, or findings. Findings contain counts and evidence IDs only.
- **Plaintext metadata:** collection times, parsed router event times (when timezone is known), event category, time-quality flags, source, firmware, observation/event IDs, positions, and generic collection health. Other dashboard telemetry, nicknames, and device inventory are not encrypted by this feature.
- **Display/search:** the localhost backend decrypts on demand. Category/time filters and counts use the metadata index; message searches inspect up to 10,000 recent candidate events in memory and visibly report truncation. Search is literal and case-insensitive. Aggregates describe stored events, not proof of complete router activity. No persistent plaintext text-search index is created. API responses are marked no-store and HTTP access logging is off.
- **Retention:** logs and their event rows expire after the configured retention (90 days by default), including the final old log snapshot. The router's finite buffer and identical repeated snapshots can still leave ambiguity; the UI exposes deduplication quality. Router event timezone is currently unknown, so filters and counts use collection time. Do not assume the Mac's timezone matches the router's.
- **Limits/recovery:** encryption protects copied database files, not an already-running authorized backend, browser display, or a compromised logged-in Mac. A running collector keeps its key in memory. Back up the database and securely preserve the corresponding Keychain item; database backups alone cannot restore readable logs. No key rotation or export workflow is implemented. A lost key is never silently replaced. FileVault complements this feature by covering other files and metadata. Legacy plaintext log databases are rejected with an offline-migration requirement because rewriting rows cannot erase old backups or filesystem snapshots; this installation had no existing plaintext logs.

The RBR40/V2.7.6.6 SOAP `GetSystemLogs` result was compared in memory to the authenticated `/FW_log.htm` textarea: all 256 normalized records matched, and newest-first ordering was confirmed. Only safe counts and comparison results were printed. On this installation, local Keychain setup and the first encrypted live collection have now succeeded (256 event rows). New installations require the setup above; ongoing collection requires the collector to be running. The collector's authentication requests can themselves appear as admin events; these should not be interpreted as unexpected human logins.

### Useful events instead of lease noise

The collector discards routine DHCP leases after using them to update an encrypted MAC/address baseline. The first address establishes the baseline; only a later different address produces an **IP address changed** event with before/after addresses. A renewal does not imply that a device joined or reconnected. Other categories are retained, including unknown messages. Admin events are not automatically dropped because the router does not reliably distinguish the collector from a person.

The event journal shows readable explanations, category counts and a collection-time activity chart. Explicit MAC addresses link events to inventory and current nicknames. Each device's detail panel shows its recent linked events and can open the filtered journal. An IP address alone is not enough to assign an event to a device: it could have belonged to a different device at that time. Text and device searches inspect at most 10,000 candidates and disclose that limit. The chart and category counts cover the selected period **before** text/category/device filters.

Messages, address-change details and the small baseline remain encrypted. Overlap detection uses an encrypted, ordered list of keyed message fingerprints for the last router buffer; it preserves repeated occurrences without retaining discarded messages. Retained snapshots contain only fresh useful messages. Known reboot epochs reset address baselines. Without uptime, a reboot or ambiguous buffer reset may be undetectable; these are observed address changes, not proof of exact change time.

To remove routine DHCP history collected by an older version, stop `make dev` with **Ctrl+C**, then run:

```bash
.venv/bin/orbi logs-cleanup --confirm
make dev
```

Cleanup is local, requires the collector lock, and preserves other events, address changes, evidence IDs and nicknames. It rewrites encrypted snapshots, checkpoints the WAL and compacts the current database. It does not contact the router, clear its logs, or erase external backups/filesystem snapshots. The command is safe to repeat. Restarting without cleanup activates filtering for new samples but leaves older routine events in history.

For broader router settings, see the [configuration coverage assessment](docs/CONFIGURATION_COVERAGE.md). Additional live reads are not enabled automatically.

## Device identification and nicknames

### Connection history

Open a device to see a presence timeline for the last 4 hours, 24 hours, or 7 days. Green means listed by Orbi, purple means absent from a successful complete device list, and hatching means no recent evidence. The change list links to both the new and previous router observations. Returns and departures count changes between comparable, recent snapshots; first observations, collection gaps, firmware changes, and adapter/source changes are not counted as confirmed returns or departures.

The Devices presence filter offers all remembered devices, currently listed devices, and devices absent from the latest list. Stale data does not qualify as current presence. Inventory rows and nicknames remain after disappearance. Open details refresh every 15 seconds without clearing unsaved nickname edits.

History is derived locally from the existing SQLite observations, so retained history appears immediately with no new router reads or migration. `GET /api/devices/{mac}?hours=24` includes `connection_history` alongside the existing raw samples. Queries support 1–168 hours and at most 6,000 in-window snapshots; omitted history is explicitly unknown. Retention still applies. Last reports are carried forward for at most 2.5 times the configured status interval (five minutes by default), then become unknown. This visual continuity is not proof of uninterrupted connectivity. Change timestamps are collection times, not precise connection/disconnection times: Orbi can report changes later than its web interface.

After updating backend code, restart `make dev` (or the deployed backend service) and reload the dashboard. The collector requires no change for this feature.

The live RBR40 configuration now uses `devices_adapter = "extended"`. Its reviewed `DeviceInfo:GetAttachDevice2` read supplies model, device type, brand and router edit flags in the same two-minute device poll. Other installations default to `basic`; explicitly select `extended` after assessing support. There is no automatic method sweep or silent fallback.

Search Devices by model, type or brand as well as name, nickname, MAC, IP and Wi-Fi band (for example, `2.4 GHz`). Connection badges show the reported band or wired connection beside device names and in device details; an unspecified wireless band stays unknown. Each device has a **Router identification** panel with the last-reported time and a link to its source observation. Orbi's classifications can be inferred or manually edited, so they are displayed as router labels, not independently proven hardware identities. Your local nickname stays in its separate MAC-keyed table and survives router name/model changes.

Unknown model/type/brand stays unknown. If you switch back to the basic adapter, the last detailed identification remains with its original observation time and evidence reference; it is not presented as newly collected. Extended snapshots preserve identification changes in device history. Unvalidated Upload/Download fields from this SOAP response are discarded and are never interpreted as usage.

## Router TLS

All router traffic is HTTPS. Configure either a private LAN IP or the explicit Orbi hostname `www.orbilogin.net` / `orbilogin.net`. Hostnames require `tls_mode = "pinned"` and the independently verified leaf-certificate fingerprint; system-only trust and insecure mode are refused for hostname targets. The hostname can resolve to public addresses while reaching the router, so DNS alone is never trusted: the pin must match before every HTTP request, including authentication. This router's working hostname passed that check. There is no HTTP downgrade, LAN discovery scan, proxy use, or redirect following.

1. **System validation** (default): `tls_mode = "system"`. Uses normal certificate chain and hostname/IP validation. This may fail for the router certificate, including a hostname mismatch when using the LAN IP.
2. **Pinned certificate** (preferred for this router): independently inspect/export the router certificate from your working Firefox admin session on a trusted LAN. Verify its SHA-256 **leaf certificate DER** fingerprint. Run `.venv/bin/orbi trust-certificate` and paste that fingerprint at its local prompt (64 hex characters; colons and spaces accepted). This saves `tls_mode = "pinned"` and `certificate_sha256` without reading Keychain or contacting the router. The collector checks that fingerprint on **every new TLS connection before sending any password, auth header, cookie or SOAP request**. This mode substitutes the independently verified pin for CA/name/expiry validation. It is not automatic trust-on-first-use. Certificate rotation causes collection to fail closed until you verify and update the pin.
3. **Explicit exception**: `tls_mode = "insecure"` disables certificate validation only in this router client's own SSLContext. HTTPS encryption remains, but server identity is not authenticated, so this is a weaker option. It is never enabled automatically and never alters global TLS behavior.

In Firefox, open the site information panel beside the router address, then **More Information → Security → View Certificate**. On a certificate warning page, use **Advanced → View Certificate**. Copy **SHA-256** under **Fingerprints** from the first (server/leaf) certificate tab. See [Mozilla’s certificate viewer instructions](https://support.mozilla.org/en-US/kb/secure-website-certificate).

To inspect a certificate you have already exported locally:

```bash
openssl x509 -in .local/router.pem -noout -fingerprint -sha256
```

Chrome's `ERR_SSL_KEY_USAGE_INCOMPATIBLE` does not prove Python/OpenSSL will work; TLS incompatibility may persist even with a pin. This must be tested on the router. The optional Firefox reader uses a fresh isolated context and cannot enforce connection-by-connection certificate pinning. It therefore refuses hostname targets before accessing credentials; use direct pinned HTTP for this hostname-based setup. With a private-IP target, it requires normal trust or an additional explicit `firefox_insecure = true` exception scoped to the router origin. It never borrows your personal Firefox profile or saves cookies to disk.

## Troubleshooting a failed first collection

Run `.venv/bin/orbi connection-check` for a bounded TLS/certificate check that never reads Keychain or sends an HTTP request. A successful handshake establishes transport compatibility only, not SOAP support. The command uses your configured TLS policy and never changes it.

- `network_unreachable`: the process cannot reach the configured address. Confirm the exact address and port in the working Firefox session, then check macOS Local Network access for the application running the collector.
- `connection_refused`: confirm the HTTPS port; the connection was rejected before authentication.
- `network_access_denied`: local OS permissions or filtering denied the connection.
- `connection_timeout`: the connection or response timed out.
- `tls_failed` or `certificate_pin_mismatch`: network access progressed to TLS, but negotiation or certificate identity failed. Verify the certificate independently; do not disable validation globally.

One-shot collection now prints each failed capability's safe error code. After a fatal connection failure, remaining capabilities in that pass inherit the error without repeating the failed login. Older history keeps its original, less specific `connection_failed` code.

## Logs and the Firefox fallback

The SOAP log operation has been compared with this router's Logs page. On other firmware, or if it fails:

1. In your working authenticated admin UI, inspect **Advanced → Administration → Logs**. Review the display page/frame path and its log container. No Apply, Clear, Send, reboot, firmware or configuration submission actions are permitted.
2. Set `logs_adapter = "http"`, `logs_path` to the reviewed `.htm`/`.html` path, and `logs_selector` to a single log container. Paths containing queries, CGI actions or dangerous action names are rejected. Direct HTTP uses HTTP Basic authentication and parses only the selected text container. No full HTML is retained.
3. For rendered content, run `make firefox`, set `logs_adapter = "firefox"`, and explicitly configure the browser TLS policy. `orbi inspect-web` reads the configured page and returns only allowed GET path names and frame paths for local review. It does not return request headers, cookies, query strings, input values or HTML. Review a frame path and set `logs_path` to that display page directly to collect it.

Firefox blocks POST, external origins, query-bearing requests, unreviewed document paths, downloads, service workers and WebSockets. It permits only the configured display page and same-origin static assets. This intentionally may block parts of the admin UI until their read path is understood. It handles HTTP Basic challenges; custom form-login workflows and POST-only read endpoints are **not yet implemented**. It launches headlessly for each scheduled log read and needs no open interactive browser.

Set `router_timezone` to the IANA timezone confirmed in the router UI (for example, `America/New_York` **only if confirmed**), and confirm `logs_newest_first`. Until then, event instants remain unknown and collection timestamps are still recorded. DST-ambiguous/nonexistent local times remain unknown. Only the router's currently enabled log categories can be collected.

## What the dashboard does

- Overview, device inventory and historical complete snapshots; MAC identity with randomization caveats. Select a device to add, edit or remove a **local nickname** (up to 80 characters). Nicknames take precedence in the inventory and overview, and search matches both names. The router-provided name stays visible and historical observations remain unchanged. Nicknames live in a separate MAC-keyed SQLite table, survive router-name changes and telemetry retention, and never change router settings. A randomized/new MAC is a separate identity; labels do not automatically transfer.
- Searchable events with category filters and pagination; source snapshots behind every event.
- Selected non-secret configuration diffs with before/after evidence.
- Aggregate Traffic Meter totals when already enabled; independent throughput charts only for validated cumulative WAN byte counters. The first release has **no live validated byte-counter adapter**. Synthetic counters exercise the chart and analysis pipeline.
- Collector health, errors, last-run durations, capability states and stale snapshots. Failed reads never turn unknown data into zero or mark every device absent.
- Local light/dark themes, responsive navigation, keyboard-accessible dialogs and evidence inspection.

A new device is not labeled malicious. Router DoS/scan labels are not classified as confirmed attacks. Deterministic findings cover first observations, selected config/firmware changes, WAN state changes, collector reachability changes, uptime decreases, repeated disconnect labels in newly observed log batches, and relevant security/port-event labels. The counter pipeline supports a conservative usage baseline rule; it cannot run on live usage without a validated source. No LLM or external analytics is used.

## Production / unattended operation

Build the UI and run the backend and collector independently:

```bash
make build
.venv/bin/orbi serve           # http://127.0.0.1:8840
.venv/bin/orbi collect         # separate terminal/process
```

The built frontend is served by FastAPI. Vite/Node is not needed at runtime. Do not expose this unauthenticated local API to your LAN or the Internet. Host/origin checks help prevent cross-site access and DNS rebinding; loopback binding is the primary boundary.

### macOS launchd

Run these per-user services under your existing Mac account after provisioning the Orbi Keychain entry and validating a live collection.

```bash
make mac-build
# Review .local/launchd/*.plist, then install explicitly:
mkdir -p ~/Library/LaunchAgents
cp .local/launchd/local.orbi-observer.*.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.orbi-observer.collector.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.orbi-observer.web.plist
```

The generator embeds this checkout's absolute paths, but no secrets. It does not install services on its own. Jobs restart on failure and run independently of terminals, dashboard tabs and chat. These per-user agents require the owning account's login session and an awake Mac; the login Keychain must be unlocked for collection. Sleep, logout and Keychain lock can cause gaps. The helper never unlocks a Keychain or requests access to unrelated entries. Logs under `.local/` contain only fixed error codes and service messages, never router payloads. To stop:

```bash
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/local.orbi-observer.collector.plist
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/local.orbi-observer.web.plist
```

### Linux user services

The provided unit paths default to `%h/github/orbi-dashboard`; edit them if your checkout differs.

```bash
mkdir -p ~/.config/systemd/user
cp deploy/orbi-*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now orbi-collector.service orbi-web.service
```

Use an always-on LAN host for reliable history. User services require a user manager; enable lingering manually if you want them to survive logout. Services have not been installed by this project session.

## Persistence, schedules and backup

- Live database: `.local/orbi.sqlite3`; fixture database: `.local/demo.sqlite3`. A mode marker rejects attempts to mix live and demo databases. WAL, foreign keys and versioned SQL migrations are enabled.
- Events and every observation carry collection time/source; known firmware is attached at collection. Per-group run records hold health, latency and fixed safe error codes. API values use UTC epoch seconds; router event instants use ISO-8601 UTC when parseable with a confirmed timezone.
- Defaults: logs 60s, device/status 120s, configuration/Traffic Meter 3600s. These are also lower bounds. Requests are serialized, at least one second apart, with an 8s default timeout (max 30s), a response-size limit, and bounded read time. A failed capability backs off across subsequent scheduled attempts (up to 6h); malformed/unsupported responses wait at least an hour. There is no login-method sweep.
- One collector lock per database directory. Use a single data directory for this router; separate directories intentionally have independent locks. The lock also covers one-shot probing, manual verification and web inspection. A restart marks incomplete runs as interrupted and resumes persisted schedules.
- Default retention is 90 days. Pruning removes old observations/events/findings/runs while keeping each non-log observation kind's latest snapshot for continuity; UI still labels old snapshots stale. Device first/last-seen inventory remains until the database is deliberately reset. Log snapshots expire strictly. Unchanged log polls retain only collection/deduplication metadata, with no repeated message buffer. Keep `.local/` private and monitor file size.
- Back up using SQLite's online backup, not a bare copy of an active WAL file:

```bash
.venv/bin/python - <<'PY'
import sqlite3
from pathlib import Path
path = Path('.local/orbi-backup.sqlite3')
with sqlite3.connect('.local/orbi.sqlite3') as source, sqlite3.connect(path) as target:
    source.backup(target)
path.chmod(0o600)
PY
```

Stop services before restoring a backup. Do not commit databases, credentials, raw captures, browser profiles or diagnostic payloads.

## Verification and tests

```bash
make test
make build
make firefox
.venv/bin/python scripts/ui_smoke.py
```

The UI smoke test launches its own backend on port 8841 with a temporary synthetic database; it exercises all views, search, filters, evidence dialogs, theme and mobile layout. Unit tests block socket connections, use sanitized fixtures, and never contact or modify the router.

For real validation, compare a small successful observation with the same admin UI screen, normalize the UI values into a local JSON file matching the observation schema, and run:

```bash
.venv/bin/orbi verify --observation 1 --ui-json .local/ui-comparison.json --page /REVIEWED_PAGE.htm
```

Read the actual observation ID from the dashboard. This command compares exact normalized values, retains only the matching field names/page/evidence ID, and records manual UI verification against the observed firmware. Collector-derived `epoch`, `deduplication` and `new_events` fields are excluded from the comparison. It never stores the input file's raw contents. A firmware change invalidates verification. A successful SOAP response alone never becomes “verified.”

See [sample schemas and integration limits](docs/CAPABILITIES.md), [architecture](docs/ARCHITECTURE.md), and [validation record](docs/VALIDATION.md).

## Firmware and support status

The **Firmware** view shows installed vs latest published versions for the router and each satellite, alongside a separate vendor-support status, timestamps and evidence links. Both this RBR40 and its RBW30 satellites are marked end of service by NETGEAR even though their reported versions match its latest releases.

Opt in with `firmware_checks_enabled = true` and `firmware_check_interval = 86400` in the private TOML, then restart your collector/backend in your own terminal (`Ctrl+C`, `make dev`). This installation has been enabled. Daily checks use NETGEAR's public catalog, send only model/locale, and never install firmware or invoke a router update action. Failed or stale checks show unknown. See [setup, verified sources, schema and limits](docs/FIRMWARE.md).
## Internet reachability checks

Opt in with `internet_checks_enabled = true` and `internet_check_interval = 60`
in your private `config.local.toml`, then restart the collector and backend (for
development, stop your existing `make dev` with Ctrl-C and run `make dev` again).
No extra Python dependency or elevated privilege is required on macOS; Linux
needs a working system `ping` command with its normal ICMP permissions.

The collector sends one IPv4 ICMP echo to Cloudflare `1.1.1.1` and Google
`8.8.8.8` each round, with a three-second process deadline per destination.
These fixed destinations receive your public IP and ordinary ping packets, not
router credentials, browsing history, logs, or inventory. DNS settings are not
changed and no DNS lookups are needed. This feature is disabled by default and
demo mode never sends probes. No automatic Telegram messages are added.

Either reply means **Internet reachable**. One or two rounds with neither reply
show **Confirming reachability**; three consecutive missed rounds show **Checks
failing**, not a confirmed ISP outage. Local execution errors are unknown unless
the other destination replies. A gap over 2.5 intervals makes the display
unknown and resets the failure streak on the next round. Scheduling is best
effort within the existing single collector loop; slow router reads can delay
a round. Scheduling and failure streaks survive restarts. Interrupted rounds
are recorded in collection health and do not count as failed probes.

Overview keeps these checks separate from the router-reported WAN state. Check
evidence shows only the two targets, reply/error results, source, timestamp, and
consecutive misses. Observations use normal retention; no packet output or
public source IP is stored. This checks IPv4 reachability from the collector's
current route (potentially a VPN), not DNS, IPv6, website health, or proof that
traffic traversed Orbi. Stop the collector or disable the setting to stop probes.

