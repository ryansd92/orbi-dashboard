# Validation record

December 2, 2026. Local development only; no commit or push, and no OS service installed.

## Passed

- Inspected the empty GitHub repository and local workspace before implementation. No AGENTS.md was present in the repository or parent chain. Read Bedrock's design tokens and card/navigation conventions without modifying that repository.
- `make setup`: pinned Python dependencies, editable package installation and `npm ci` completed. npm reported no dependency vulnerabilities at install time.
- Python regression suite: **42 tests** covering namespace-aware SOAP parsing, wrapperless auth replies, invalid/empty snapshots, custom subnet addresses, selected-field normalization, secret-pattern omission, log timezones/DST, ordered-overlap multiplicity/ambiguity, configuration diffs, first/last device history, counter gaps/reset/reboot/wrap, baseline sample thresholds, firmware verification invalidation, failure/backoff/recovery, disabled Traffic Meter, allowlist enforcement, certificate-pin rejection before credentials, process locks, retention, evidence links, API origin/host checks, demo/live database isolation, and manual UI-comparison bookkeeping. Test sockets are blocked; no tests contact the router.
- `npm run typecheck --prefix frontend` and `make build`: TypeScript and production bundle succeeded.
- `scripts/ui_smoke.py`: Playwright Firefox exercised all six views, device search/history, event search/category filtering, evidence dialogs, before/after diffs, chart-period selection, light/dark theme, desktop (1440px) and mobile (390px). No page errors, unexpected external requests or viewport overflow. Test backend and temporary synthetic DB are isolated from live config.
- Visual inspection of desktop overview, mobile overview and dark collector screenshots. Generated fixture-only screenshots are ignored under `.local/qa/`.
- `make demo`: independent backend and frontend started successfully; UI HTTP 200 and Vite API proxy returned explicit `mode=demo`. Preview processes stopped after QA.
- `pip check`: no broken requirements.
- `scripts/launchd.py` generated reviewable local plists; `plutil -lint` passed for both. Nothing was loaded into launchd.
- Git ignore checks cover credential file, private data, virtual environment, node_modules, build output and TypeScript cache.

The full suite emits one upstream deprecation warning: Starlette's test client recommends transitioning from httpx to httpx2. It does not affect these passing tests or production requests (the router client uses standard-library HTTPS).

## Physical router

Two bounded unauthenticated HTTPS connection checks to `172.16.0.1:443` failed immediately, before TLS or authentication. No local password file was provisioned during this session. Consequently:

- No real SOAP login, read method or authenticated web request was tested.
- No actual router certificate was obtained or trusted; pinning is implemented and tested with a mocked mismatch, not validated against this router's TLS stack.
- No library operation is asserted to work on RBR40 / V2.7.6.6.
- No operation is asserted to be definitively unsupported by that firmware.
- The optional Firefox adapter is implemented, but real router Basic authentication, frame paths and selectors remain unverified. UI QA uses a different, local fixture application.
- Traffic Meter state/units, uptime shape, log timezone/order, satellite schema, port mappings, and cumulative WAN byte counters remain unverified.
- There is no live throughput or per-device usage source in this release. Charts and the usage-baseline rule were tested with synthetic counters only.
- User-reported interactive Firefox access and enabled log categories are documented as user-reported facts, not collector evidence.

## Still needed locally

1. Check collector-process access to the router; the Mac is on the home LAN and interactive Firefox works. The tool process reported EHOSTUNREACH before TLS, which does not establish that the Mac is disconnected.
2. Run `.venv/bin/orbi keychain-provision` in your own terminal, then `.venv/bin/orbi trust-certificate` using the SHA-256 fingerprint from Firefox.
3. Run the small default `orbi collect --once` pass and compare successful info/device observations with the authenticated admin UI.
4. Test optional allowlisted capabilities one at a time; record UI comparison evidence. Review actual Logs display paths before enabling HTTP/Firefox collection.
5. Install an unattended service only after the small live pass is stable. Always-on behavior, router stability over extended polling, certificate compatibility and real data quality need on-router observation.

## Local device nicknames

Added migration 002 and a separate MAC-keyed `device_nicknames` table. The collector continues to update router-owned fields independently. Validation now passes **45 tests**, including upgrades from the previous schema, nickname persistence across router renames/absence/retention/reopen, input validation, local-write request boundaries, and clearing a nickname. TypeScript and the production build pass. Firefox QA additionally exercised saving, searching by nickname, preserving the visible router name, reloading persisted labels, and removing a nickname. The fixture-only editor screenshot is `.local/qa/device-nickname.png`. No router contacted or changed.

## macOS Keychain build

Built the fixed-entry Swift helper, ad-hoc signed it, and verified the signature. `make mac-build` produced the frontend bundle and reviewable launchd plists. An unchanged helper build preserves its identity. Native guard checks rejected arbitrary selectors and a regular-file secret output target before any Keychain API was called. The SDK emits deprecation warnings for legacy local-Keychain/ACL APIs; no claim of future API compatibility is made.

The Python suite now passes **57 tests**, including fixed secret IPC, bounded helper failures, no plaintext fallback, config conversion without password storage, no Keychain access from API requests, and per-batch credential failure handling. The Firefox smoke suite still passes. No real Keychain entry was created, enumerated or read, and real add/read/rotation/ACL behavior remains unverified pending local provisioning. No services/account were installed or created. The chosen deployment uses the existing Mac account with an explicit per-item read ACL. A separate Mac account is not required for this setup.

## Certificate setup and per-item Keychain access

The current suite passes **67 tests**. Added a local `orbi trust-certificate` command that accepts only a SHA-256 fingerprint independently obtained from Firefox, saves the pin atomically with private permissions, and never contacts the router or resolves credentials. Tests cover malformed/incorrect-length fingerprints, unchanged settings after rejection, Keychain/config preservation, symlink refusal, interactive-terminal requirements, successful pin matching, rejection after certificate rotation, and unchanged system TLS defaults. Runtime `ORBI_DATABASE` overrides are no longer accidentally persisted by setup commands.

The native reader and provisioner are separate signed executables. Native checks confirmed that mutation commands are rejected by the reader, read commands are rejected by the provisioner, and the reader does not link `SecItemAdd` or `SecItemUpdate`. Both signatures verify. These checks do not read or modify any Keychain entry. The intended item ACL grants the reader decrypt access only; real provisioning and OS enforcement still require verification after the user provisions the entry locally.

Corrected setup instructions to use the user's existing Mac account, as requested. No separate account is needed for this per-item ACL design. No local credentials or certificate pin were provisioned by the agent. The Mac is on the home LAN and Firefox accesses the admin UI; the agent process's TCP attempt returned EHOSTUNREACH before TLS. Also, `www.orbilogin.net` resolved to public addresses in this process, so the collector remains fixed to the configured private IP and does not send credentials to that hostname. No live SOAP/HTTP operation is newly verified by these changes.

## Reader authorization repair

After the user's real `credential-check` failed, inspected only the fixed Orbi item's reference and access metadata, with dialogs disabled and without requesting its password. The login Keychain was unlocked, the decrypt ACL named the expected reader, and the partition list contained exactly the provisioner's code hash rather than the reader's. This identifies an omitted code-identity authorization step in the original setup.

Added `credential-authorize`: the native reader permits a macOS prompt only for this explicit terminal-only operation. It never outputs the password. Python then starts a separate noninteractive check and reports success only if that check succeeds. Routine reader calls still disable prompts; the collector cannot invoke authorization through its normal credential interface. Locked Keychains and reader-approval failures now have distinct fixed error codes and guidance, with batch failure/backoff handling retained.

Built and verified signatures for both native executables. Native guard checks confirmed unattended authorization is refused before Keychain access, reader mutation commands and provisioner read commands are rejected, and the reader does not link item add/update/access-write APIs. The Python suite passes **76 tests**, including cancellation, terminal enforcement, bounded attended authorization, mandatory fresh background checks, safe error mapping and collection backoff. A real noninteractive check safely returned `keychain_reader_authorization_required`; no approval dialog was launched and no credential was obtained. The user must run the attended command locally to complete approval. Router authentication remains unverified. No router settings changed and nothing pushed.

## Background credential access confirmed

After the user completed local authorization, `.venv/bin/orbi credential-check` succeeded from the agent process without a prompt or secret output. No helper changes or rebuild were needed after that approval. The independently supplied certificate pin is configured. An unauthenticated pinned TLS check still failed at TCP with EHOSTUNREACH, before certificate exchange; a separate bounded curl check also failed to connect. The Mac has address 172.16.0.20 on en0 and a route to 172.16.0.1. This leaves process-specific network access unresolved, not a demonstrated TLS or router-password failure. A one-shot collection from the user's own terminal is the next diagnostic step; no authenticated router read has yet been verified.

## First successful physical-router collection

The user confirmed that the private IP does not open the admin UI, while `https://www.orbilogin.net` does. An unauthenticated TLS handshake to that hostname negotiated TLS 1.2 and exactly matched the independently supplied Firefox certificate fingerprint. DNS returned public addresses; no credential was sent during this identity check. The failed private-IP path therefore does not establish a general Local Network permission denial.

Added narrowly allowlisted Orbi hostname support with mandatory pinning, including validation at transport construction. Hostname targets cannot select system-only trust or an insecure exception. The optional Playwright adapter refuses them before credential lookup because it cannot enforce the pin per connection. Updated the ignored local configuration to the successfully checked hostname, preserving the certificate pin and Keychain source.

The default two-read pass then completed with **0 failures**: SOAP v2 authentication succeeded; observation 2 contains live model RBR40 / firmware V2.7.6.6, and observation 3 contains 14 attached devices. Both have source `soap`, `demo=0`, and firmware attribution. They remain `supported_unverified` pending exact UI comparison. Basic-authenticated GETs of `/` and the observed `/index.htm` display path also succeeded; only display-path inventories were printed, with no raw HTML, headers or credentials retained.

The suite passes **93 tests**, including specific connection-error categories, closure/secret redaction on failure, batch backoff, credential-free connection checks, mandatory hostname pins, changed-certificate rejection before HTTP authentication, and Firefox hostname refusal. `connection-check` and one-shot collection now show actionable safe diagnostics. No router setting changed; HTTPS remains enabled. Optional telemetry, UI comparisons and continuous live polling are still to be assessed. Nothing pushed.

## Extended attached-device identification

Reviewed `netgear.js`'s explicit `GetAttachDevice2` implementation; it performs a single getter without configuration sessions. Stopped the local development supervisor cleanly before probing under the collector lock. The RBR40/V2.7.6.6 response contained 15 devices. For the device in the user's Orbi screenshot, selected fields exactly matched SONOSZP / ZonePlayer ZP100 / Smart Speaker; DeviceBrand was Sonos, and model/type user-edit flags were false. No full router payload was retained. A single credential-free GET to the shown device's Sonos description endpoint failed with EHOSTUNREACH, so the physical model is not independently confirmed.

Implemented an explicitly selected extended adapter, strict nested-XML parsing, migration 003, MAC-joined model/type/brand/edit flags with timestamps/evidence, inventory search, and a Router identification panel beside the independent nickname editor. Unknown values remain null. Upload/Download and other unrelated SOAP fields are omitted. Old details retain their original timestamp if basic collection resumes; switching adapter invalidates prior UI verification. Live configuration now selects the successfully tested extended read at the existing 120-second interval.

Validation: **100 Python tests pass**, TypeScript/production build pass, and isolated Firefox QA passes all six views plus model/brand search, provenance, nickname persistence and mobile layout. Inspected the synthetic identification-panel screenshot. A full live info+extended-devices pass completed with zero failures; the extended device read took about 1.96 seconds in that pass. Restarted local development services with logs at `.local/dev.log` and supervisor PID in `.local/dev.pid`. No router settings or existing nicknames were changed. No commit/push.

Live UI follow-up: verified the restarted dashboard in non-demo mode; searching the screenshot MAC returned one device, model/type/brand were visible, and the nickname editor remained available. No nickname was changed.

Investigated the user's three unexpected GE classifications using retained observations only. All three have prefix 34:13:43, which the current IEEE OUI registry assigns to GE Lighting, and router-reported GE_LIGHT names. They appeared in all 35 available complete snapshots at the time of review, including the first successful collection; this does not establish their actual network join dates or ownership. Orbi reports 2.4 GHz connections. GE/Cync also sells Wi-Fi plugs and wall switches, so the category is not proof of a light bulb. No device was blocked, reset, scanned or reconfigured. Physical identification remains unresolved.

## Visible Wi-Fi band details

Confirmed that the existing collector/API already supplies `connection=2.4GHz` for all three GE-labelled entries. The device detail panel omitted that field and the inventory placed it in a separate table column. Added visible connection badges beside inventory/recent-device names and in device details, a clearer Connection / Band column, consistent GHz formatting and searchable band labels. Unknown connections/bands remain unknown; device type is never used to infer a band. The detail panel shows the connection's last-observed time independently of model-identification time.

Production TypeScript/Vite build and isolated Firefox QA pass, including 2.4 GHz, 5 GHz and wired labels plus band search. No backend, collection schedule, stored identities, nicknames or router settings changed. No push.

## Device presence refresh (2026-12-02)

Investigated the unplugged Samsung TV at 172.16.0.4. Saved SOAP snapshots still listed its MAC at 14:26:27 EST and omitted it at 14:28:34 EST; the inventory projection correctly set present=0. The Sonos at .12 remained separately listed. This establishes a reporting delay, not its cause or a guaranteed router disconnect-detection time.

Fixed an independent UI issue: device details previously fetched only when opened. They now refresh with the 15-second dashboard poll, preserving unsaved nickname input. Added current presence to details and overview cards, the full snapshot timestamp to inventory, and changed “Observed” to “Listed by Orbi” to clarify the evidence. Historical device records remain visible. Added isolated Firefox coverage that removes a device from a temporary fixture snapshot while its dialog is open and verifies both presence updates and nickname draft preservation.

## Connection history (2026-12-02)

Implemented a bounded, read-only history projection from retained device snapshots. No schema migration or collector behavior change. Tests cover transitions and evidence links, a window-boundary anchor, first observation, missing samples and stale tails, source/adapter changes, retention, duplicate timestamps, the 6,000-snapshot cap, API validation, and nickname preservation. All 106 Python tests passed; TypeScript and production build passed. Firefox fixture QA passed presence filters, period selection, automatic timeline updates during an unsaved nickname edit, evidence navigation, and desktop/mobile layouts, with no external requests or JavaScript errors. Screenshots were visually inspected.

Restarted the existing local development supervisor to load the backend. Verified the live TV history endpoint against retained observations: its departure at 14:28:34 EST links to observation 169 and subsequent return at 14:36:57 EST links to observation 177. Live history displayed in Firefox; saved GE light nicknames remained intact. These are router reporting times, not exact physical disconnect/reconnect times. No router settings were changed and no extra router probes were needed.

## Private router log collection (2026-12-02)

With the user-managed development server stopped, performed serialized bounded reads using the existing pinned HTTPS transport and existing router credential reader. SOAP GetSystemLogs succeeded. Followed display references from index.htm to adv_index.htm, then the observed advanced.js asset to FW_log.htm. Compared the single textarea's normalized records to SOAP in memory: 256/256 records matched exactly. Independently checked all 256 parseable router timestamps were newest-first. Router timezone remains unconfigured. No log messages, raw pages, auth headers, cookies, or credentials were printed or persisted during discovery. Existing live SQLite contained zero log observations/events before encryption implementation.

Implemented AES-256-GCM encryption before database/WAL writes for live log observations and event messages, plus a separate fixed-item Keychain reader/provisioner. Existing router-password binaries were not rebuilt. Native log helpers compiled and signed successfully (legacy Keychain API deprecation warnings remain). Plaintext metadata supports indexed category/time filtering and category/hourly aggregation; full-text search decrypts a bounded candidate set locally and indicates truncation. No plaintext FTS index, automatic key replacement, or plaintext fallback. Existing plaintext log databases require explicit offline migration. Logs now expire even when they are the final old snapshot.

115 Python tests passed, including ciphertext/plaintext scanning of temporary SQLite/WAL files, reopen, deduplication, tampering, wrong context/key, key-unavailable prefetch failure, search/filter/pagination/aggregate behavior, retention, legacy refusal, and search-limit disclosure. TypeScript and production build passed. Firefox fixture QA exercised the journal and history without live-router access. Production server was not restarted. Real encrypted storage/collection is pending the user's attended `orbi logs-setup` Keychain authorization; no production key was provisioned by the agent.

### Encrypted live collection verified

After the user completed attended Keychain setup, the dedicated log reader succeeded without prompts. Local configuration enabled SOAP logs at 60 seconds. One serialized live collection completed with zero failed reads and stored one encrypted log snapshot and 256 encrypted event rows. Verified all log storage envelopes, successful authenticated decryption, absence of the encryption key and complete private log messages in current SQLite/WAL files, and in-process localhost API behavior for message search, category filtering, aggregates, and source evidence. No private messages were printed. Backend/frontend ports 8840 and 5178 remained free; the production server was left stopped for the user to start.


## Selective logs and device-linked events (2026-12-02)

Implemented deterministic DHCP filtering before persistence: first leases establish an encrypted baseline, same-address renewals are discarded, and changed addresses retain before/after context. Ordered keyed fingerprints replace repeated stored raw buffers while preserving overlapping-record multiplicity. Checkpoint and event writes are atomic; known reboot epochs reset lease comparisons. Non-DHCP and unrecognized messages are preserved.

Added readable event explanations, explicit-MAC device/nickname links, device filters, a collection-time activity chart, and recent router events in device details. IP-only messages are intentionally unassigned because current IP ownership does not establish historical identity. Device and text filters disclose the bounded 10,000-event search, and device details flag stale collection. Existing backends that ignore the new device filter are detected rather than displaying unrelated events as device history.

Validation: **123 Python tests passed**, including baseline persistence, ciphertext storage, duplicate-buffer suppression, historical cleanup and replay, nickname search and MAC matching, known reboot handling, interrupted-write rollback, and cleanup rollback on a corrupt event. TypeScript/production build passed. Isolated Firefox QA passed device-to-event and event-to-device navigation, IP change display, original-message disclosure, filters, evidence, all existing views, and 390px mobile layout; no JavaScript errors or external browser requests. Desktop/mobile event screenshots were inspected. One existing Starlette/httpx deprecation warning remains.

Used SQLite's backup API to copy the running production database into a private temporary directory. All log contents remained encrypted on disk and were processed only locally in memory. The copy contained 261 events and 18 log snapshots. Cleanup removed 251 routine DHCP events, retained 10 events including one address change, and rewrote encrypted snapshot evidence. Re-ingesting the original latest buffer produced no duplicate events. Only aggregate counts were printed. The temporary copy was removed after validation; the production database was not cleaned or changed by this check.

The user-managed production collector/backend remained running older code. No production process was stopped or restarted, and no extra router reads were made. To activate, the user must stop `make dev`, run `.venv/bin/orbi logs-cleanup --confirm`, and start `make dev` again. The cleanup has been authorized but cannot run while the existing collector holds its lock. Configuration expansion was assessed in CONFIGURATION_COVERAGE.md; no additional capability is claimed verified or enabled. No commit/push.


## Optional Telegram notifications (2026-12-02)

Implemented local terminal bot pairing through a random private-chat challenge, an owner-only gitignored token/chat file, an explicit test-message command and notification status. Migration 005 adds a transactional device-presence checkpoint and persistent delivery queue. New-MAC and observed-return alerts are opt-in; initial activation is quiet, ordinary restarts preserve queue/state, repeated observations do not repeat alerts, and observation gaps/source/adapter/firmware changes do not create false return transitions. Demo mode never reads Telegram credentials or sends messages.

Delivery uses a fixed Telegram HTTPS origin with validated TLS independent of router TLS exceptions, no redirects/proxies, bounded response reads, persisted global pacing/backoff, retry-after handling, expiry and attempt limits. Health exposes safe status/counts rather than tokens or raw responses. Pairing/reset cancels older pending alerts. The frontend shows Telegram health and accurately identifies optional outbound device metadata instead of claiming every datum stays at home.

**137 Python tests passed**, including quiet baseline, new/return transitions, nickname rendering, restart persistence, absence thresholds, source/gap resets, transactional rollback, rate-limit retry/recovery, expiry, destination changes, disabled/demo isolation, private file checks, challenge pairing, safe health output, TLS/redirect/error redaction, setup preservation of router settings and an end-to-end mocked collector delivery. TypeScript/production build and Firefox fixture QA passed, including the Telegram health panel and existing views. Existing Starlette/httpx deprecation warning remains.

No real Telegram token was provisioned, no message was sent, no router request was made for this work, and no production process was stopped or restarted. Live Telegram delivery remains unverified until the user creates a bot, runs telegram-setup and telegram-test locally, then restarts their collector. No commit/push. Setup and limitations are documented in TELEGRAM.md.


## Dedicated Telegram Keychain token (2026-12-02)

Changed new Telegram setup to default to a dedicated login Keychain item, with a separate fixed-entry native reader and attended provisioner. The reader queries only service local.orbi-observer.telegram / account bot-token and receives decrypt-only trust for that item; no generic selectors, enumeration or item-write commands are exposed. Existing router-password and log-encryption helpers were not edited or rebuilt. Setup verifies a fresh noninteractive read and exact token match before writing token-free Telegram metadata. Existing tokens require an explicit --replace-token to rotate. Keychain mode rejects plaintext token fields and never falls back to file mode. Explicit non-Mac/file setups remain supported.

Built and ad-hoc signed both Telegram helpers. Verified signatures, rejected mutation/enumeration commands on the reader, rejected reader commands on the provisioner, rejected unattended authorization and non-pipe secret output, and inspected reader imports to confirm it contains no SecItemAdd/Update/Delete or ACL-write APIs. These guard checks reject before querying Keychain; no real item was created/read and no approval dialog was launched. Legacy Keychain API deprecation warnings remain, matching the existing per-item ACL approach.

**142 Python tests passed**, including token-free setup metadata, preserved router configuration, fixed helper path/permissions, no unattended provisioning, explicit replacement, mandatory fresh background verification, fail-closed reads and no token output. No frontend changes needed. No Telegram settings file existed on this installation at the read-only check, so there was no saved plaintext token to migrate. Actual token provisioning, macOS approval and live Telegram delivery remain for the user's local telegram-setup / telegram-test steps. No server restart or push.


## Satellite inventory, backhaul and history

December 2, 2026: reviewed the upstream `DeviceInfo:GetAllSatellites` getter before a bounded read under the collector lock. The physical RBR40/V2.7.6.6 returned two RBW30 satellites, each reporting V2.6.2.6 and 5 GHz backhaul. Followed the actual Attached Devices page references to its read-only `/DEV_device_info.htm` data request. Both nodes matched on MAC, name, IP, parent MAC, normalized band and Good status. This establishes status code 2 → Good for this router model/firmware only. One UI model label is generic; satellite firmware and signal units remain independently unverified.

The integrated collector stored live observation 447 with zero failed reads; the satellite operation took approximately 317 ms in that pass. Partial UI-comparison evidence is observation 448, storing only field names, count, page path and the source observation reference. A direct UI request after SOAP authentication initially returned authentication_failed; a fresh Basic-authenticated index read followed by the data page succeeded. This does not affect the SOAP-only scheduled adapter. No full response, serial number, cookie or credential was retained or printed. The capability remains supported_unverified because the comparison covers selected fields, not the full normalized object.

Migration 006 adds a separate satellite inventory. Snapshot history, presence gaps and per-satellite evidence are available through `/api/satellites` and `/api/satellites/{mac}`. API reads against the live database returned both nodes and readable histories. Local configuration now enables satellites at the existing 120-second status interval, preserving all other settings including Telegram. Satellite collection does not enter the device notification path. No production process was started, stopped or restarted; the user runs `make dev` in their terminal.

Validation: **156 Python tests passed**, including selected-field parsing, custom subnet, empty/malformed/duplicate responses, unknown values/status codes, firmware-specific interpretation, failure backoff/recovery, rollback on incomplete snapshots, client/notification separation, presence transitions/gaps, API history and stale/never-observed states. TypeScript and production build passed. Isolated Playwright Firefox QA passed seven views, satellite cards/history, evidence scoped to one satellite, existing nickname/event flows, desktop/mobile and dark theme, with no JS errors, unexpected external requests or viewport overflow. Screenshots contain synthetic data only. Physical satellite disconnect/reconnect behavior and long-running stability have not been tested; fixtures cover these transitions without touching the live router.


## Devices attached to each Orbi node

Added allowlisted `ConnAPMAC` normalization to the existing extended-device read, `/api/topology`, MAC-based joins with firmware/freshness checks, grouped client lists, a Connected to column/filter, and satellite detail links. Nicknames are joined locally and unnicknamed clients keep the light-orange treatment. No new migration, credential, polling group, or scheduled router request is required. Basic/legacy device observations lack the field and resolve to unknown rather than to the router.

The production collector was initially running, so no live probe overlapped it. After the user stopped it, a bounded info/devices/satellites pass succeeded. All 13 device-to-node MAC assignments matched the authenticated UI. Live observation 459 reported seven clients on Orbi Router, six on floor2hall and zero on floor1great-room. Partial comparison evidence records only matched field names/count and a source reference. The router MAC was independently matched to the UI and to the satellites' common one-hop parent. An initial Basic-authenticated UI request failed; a later bounded index/data-page read succeeded. No raw responses, cookies, passwords or serial numbers were retained. No Telegram message was sent during validation and no production server was started or restarted.

Also traced the user's TV Exercise Room discrepancy. The earlier Telegram observation contained its MAC. New successful SOAP reads and the admin data page both omitted that MAC. A collection gap prevents identifying its actual departure time; this is not evidence that dashboard refresh stopped. Added explicit latest-list collection time, presence explanation and scoped evidence beside last observed in device details. Physical TV power/network state remains user confirmation, not an inferred fact.

Validation: **165 Python tests passed** (including normalization, invalid IDs, MAC joins, nickname preservation, roaming/history, absent clients, unknown/partial counts, stale samples, firmware mismatch, ambiguous root parents and the read-only API). TypeScript/production build passed. Isolated Firefox QA passed connection-point filters/counts, three node groups, client drilldown and scoped connection evidence, existing device/nickname/log flows, desktop/mobile and dark theme; no JS errors, external requests or overflow. Live storage and demo fixtures remain separate.


## Telegram departure alerts and observed session duration

Added migration 007, persistent notification sessions, and a configurable departure confirmation threshold (default two successful absent polls). The scheduled collector enqueues one departure per observed session, with an immutable last-device identity, arrival/departure time bounds, supporting observation IDs and estimated duration. Already-present baseline devices report only their observed span and unknown start; one baseline sighting reports unknown duration. Confirmation/retry delay never adds time to the session. Normal restarts retain timing; long gaps, untracked observations, firmware/source/adapter changes and known reboot epochs reset continuity. Old absences are not replayed on upgrade. The extra session table preserves older running collectors' original presence-table insert shape until the user restarts them.

Validation: **186 Python tests passed** and TypeScript/production build passed. New tests cover exact duration bounds, baseline/one-sighting limits, one-poll disappearance, confirmed absence, duplicate suppression at the maximum threshold, restart persistence, incomplete reads, gaps/reboots/source changes, intervening untracked collection, disable/re-enable, legacy checkpoints, expired starting evidence, immutable retries after reconnection, configuration bounds, and scheduled collector delivery with a fake Telegram transport. A synthetic message preview produced 28m–32m for first listed 09:02, last listed 09:30, first missing 09:32 and confirmed missing 09:34. All tests block live network access. No live router read, external message, credential change or production restart was performed for this change. Real departure delivery remains to be exercised after the user's restart; the existing Telegram transport previously passed their live arrival test.

## Firmware and support catalog — December 2, 2026

Implemented a public catalog adapter/cache/scheduler plus `/api/firmware`, Firmware view, and Overview support notice. Observed the public product-page guest request in isolated Firefox, then verified direct no-cookie standard-TLS responses for RBR40 and RBW30 using the production adapter. Latest flags and EOL booleans match the rendered public pages. No live router requests, firmware downloads/updates, production server restarts or Telegram posts were performed for this feature. This home's private config opts in to daily checks; user restart activates scheduling.

Added 26 network-blocked fixture tests for schema/model/latest ambiguity, numeric comparison, support vs version status, stale/absent nodes, daily scheduling, retry bounds, persistence/recovery, authentication independence, fixed TLS/HTTP transport, redirects/response bounds and API privacy/evidence. Full suite: 212 passed (existing Starlette/httpx deprecation warning). TypeScript/Vite build passed. Browser QA includes the eighth Firmware view and selected satellite evidence. Live ongoing daily scheduling has not yet been observed.
