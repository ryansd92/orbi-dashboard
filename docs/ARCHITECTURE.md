# Architecture

```mermaid
flowchart LR
  Router[Orbi LAN HTTPS] --> Transport[Allowlisted SOAP / HTTP / isolated Firefox]
  Config[Private local settings] --> Transport
  Keychain[Fixed Orbi Keychain item] --> Helper[Dedicated native helper]
  Helper --> Transport
  Transport --> Normalize[Selected field parsing]
  Normalize --> Collector[Independent serialized collector]
  Collector --> DB[(SQLite WAL + migrations)]
  DB --> Outbox[Optional durable alert queue]
  Outbox --> Notifier[Collector Telegram delivery]
  Notifier --> Telegram[Paired private Telegram chat]
  DB --> API[FastAPI on localhost]
  API --> UI[React dashboard]
  Fixture[Explicit synthetic fixture seed] --> Demo[(Separate demo SQLite)]
```

## Boundaries

`transport.py` owns TLS, pin checks, authentication and the finite SOAP allowlist. It never follows redirects or sends credentials before a successful pin check. `browser.py` is an optional fresh Firefox context with a request guard; it has no trace/HAR/persistent profile. `parsing.py` rejects unexpected schemas and normalizes only known fields. `config.py` checks private file permissions, private literal router IP or a narrowly allowlisted Orbi hostname, intervals and TLS settings. Hostname targets require an independently verified certificate pin on every connection; public DNS resolution does not replace the pin. The Firefox adapter refuses hostname targets because it cannot enforce that check before credentials.

`credentials.py` resolves the selected password source only when a router adapter needs it. In Keychain mode it launches `.local/bin/orbi-keychain` over private pipes with fixed arguments, no secret environment variables, a bounded timeout, and no plaintext fallback. The Swift helper queries exactly one service/account in the current account's login Keychain, with user interaction disabled for collection/checks; it never enumerates entries. An explicit terminal-only `credential-authorize` step allows a macOS approval for this reader and item, then verifies access using a fresh noninteractive process. The item ACL grants decrypt/read access to that native reader, not a general Python interpreter or `/usr/bin/security`. A separately built provisioning executable handles creation and explicit rotation; the runtime reader contains no add/update operations. The web API never resolves the Keychain credential. Deployment uses the existing macOS account and this item’s access controls; no other Keychain items are queried or granted access. See [KEYCHAIN.md](KEYCHAIN.md).

`collector.py` schedules capabilities independently with persisted last-attempt times and exponential backoff. It serializes operations, stops the batch after fatal auth/transport failures, and records failed runs without fabricating telemetry. A filesystem lock covers a run/service lifetime. No backend route starts collection or changes router settings.

`store.py` writes observation, inventory, event and finding updates transactionally. Findings refer to current and previous evidence IDs. Failed device snapshots roll back instead of clearing presence. Logs retain ordered snapshots to make overlap and ambiguity inspectable. Retention uses foreign-key cascades so expired findings/events do not silently keep broken primary evidence links; the previous-evidence link can become null after retention. First/last device times persist independently.

`api.py` exposes explicit telemetry read views and a local nickname write endpoint (`PUT /api/devices/{mac}/nickname`). Nicknames are stored in `device_nicknames`, joined onto inventory responses, and never written by the collector. Migration 002 preserves existing inventory and history. Migration 003 adds a separate `device_details` projection, joined by MAC, with model/type/brand, edit flags, observed time and an observation reference. The extended SOAP reader allowlists those fields and excludes unvalidated transfer counters. Snapshots retain model changes; returning to basic collection retains the older details with their original timestamp. Switching device adapters invalidates previous UI verification. Empty/whitespace labels clear the nickname; input is limited to 80 printable characters. Writes require a JSON body and the non-simple `X-Orbi-Local: 1` header; no CORS is enabled. Host/origin checks, no-store responses, restrictive CSP and loopback binding protect the local dashboard boundary. Router operations remain read-only. Credentials do not cross into API responses, Vite environment variables, client bundles or browser storage. No third-party fonts, CDNs, analytics or telemetry are loaded. The build artifact is served by the backend in production.

## Extension points

Add a capability by researching its safety, adding one explicit service/action, a strict selected-field parser, sanitized fixtures and failure tests, and then comparing live evidence with the admin UI. Do not add blanket method enumeration or a raw response endpoint. Satellite and port-mapping adapters remain intentionally absent until their actual schemas are known. Unsupported methods are not interchangeable with malformed or unavailable telemetry.

For a real counter adapter, require validated interface scope (WAN, not LAN/backhaul), byte units, counter width, boot/reset epoch, polling interval and a plausible upper bound. Then add it to the live ingestion gate deliberately. Counter baselines must not bridge unknown epochs, clock reversals, excessive gaps, reset counters or ambiguous wraps. Wrap correction is permitted only with a known width and plausible boundary crossing. Missing samples are gaps, never zero traffic.

A future summarizer should consume a separately redacted finding projection with typed reason codes and evidence IDs. The current API is local and includes device identities; it is **not** an approved external-summary payload. There is no LLM integration in this release.

## Repository layout

- `orbi/`: backend, collector, adapters, normalization, storage, CLI.
- `orbi/migrations/`: numbered SQL migrations (applied automatically).
- `frontend/`: Vite React app, TypeScript and local CSS.
- `tests/fixtures/`: synthetic/sanitized XML and HTML; no live router captures.
- `scripts/`: credential provisioning, development supervision, launchd generation, browser smoke test.
- `deploy/`: Linux user service examples.
- `.local/`: ignored private databases, local test screenshots and generated deployment files.

Dependencies are pinned in `requirements-dev.lock` and `frontend/package-lock.json`; top-level project manifests describe compatible ranges. The installation lock was generated on Python 3.13/macOS. Browser binaries are installed explicitly with `make firefox`.

## Encrypted router events

`log_crypto.LogCipher` uses cryptography AESGCM with a 32-byte Keychain key, 12-byte random nonces, and authenticated database UUID/table/row contexts. `Store` encrypts live log observation payloads and event messages before executing writes; inserts initially contain empty placeholders in the same transaction, never plaintext. A persistent encrypted key-check prevents accidentally appending under a different key. Legacy plaintext logs are refused rather than silently rewritten. Demo stores remain explicitly synthetic.

Event time, observation time, category, source/firmware through observation references, IDs, and collection health remain indexable. Migration 004 adds the category/time index. API reads decrypt only locally, and the event-list snapshot exposes summary metadata instead of all messages. Text search scans at most 10,000 candidates after time/category filters with an explicit truncation flag; category and hourly counts use all metadata in the selected period. No FTS/plaintext index or external search service is used. Key failures return a fixed 503 error; device/status pages continue working. Log-related findings contain counts and evidence IDs, not messages or addresses.

The collector verifies encryption readiness before fetching logs. The default 60-second interval, request serialization, TLS pin, and persisted backoff still apply. Logs and dependent event rows expire under retention even when the final snapshot is old. The server must be restarted by the user after backend changes.


### Log selection and device association

`event_labels.py` derives readable explanations and explicit MAC identities in memory. `log_policy.py` compares each fresh chronological DHCP record with a bounded (4,096-device) encrypted address baseline. Initial/same-address leases are suppressed; differing addresses retain encrypted before/after context. Malformed/unrecognized messages are retained rather than guessed away. Known uptime epochs reset the baseline; baseline entries expire with log retention.

The encrypted `log_checkpoint` metadata value contains ordered HMAC-SHA256 message fingerprints, the lease map and epoch. A domain-separated keyed fingerprint prevents an offline message dictionary attack using a copied database. The normal suffix/prefix overlap algorithm operates on these fingerprints; multiplicity is preserved. Checkpoint, retained observation, events and findings commit atomically. Snapshots retain fresh selected messages only; unchanged polls remain observable without duplicating private messages. A failure rolls back the checkpoint too, so a retry cannot silently skip uncommitted events.

`logs-cleanup --confirm` is an offline operation under the collector lock. It decrypts existing events in memory, applies the policy chronologically, preserves surviving IDs, rewrites snapshot evidence and seeds the overlap checkpoint from the original latest buffer. Encryption/decryption failures abort the transaction. Current-file compaction follows the commit; external backups remain outside its scope.

The API joins explicit MAC addresses against inventory and current nicknames after decryption. It does not create plaintext identity indexes or infer historical ownership from today's IP. Device-filtered queries use the same bounded scan and truncation disclosure as text searches. Category/time aggregates count retained events by collection time; initial import bursts are not evidence of a real-time activity spike.


## Optional Telegram alerts

Migration 005 adds per-device absent-sample state and a transactional outbox. The collector alone enables notification observation in `Store`; backend reads and demo ingestion cannot enqueue or send alerts. Device snapshots, baseline checkpoints and queue entries commit together. First activation establishes a quiet baseline. Source/firmware/adapter changes, gaps longer than 2.5 intervals, and untracked observations reset return comparisons rather than inventing connectivity transitions. The persistent inventory distinguishes genuinely first-observed MACs from returns.

Migration 007 adds a separate `notification_sessions` table and nullable outbox details, preserving the original two-column presence-table writes for an older collector until the user restarts it. Each session keeps first/last sightings, the preceding absent-poll time when known, first absence, evidence references and an emission marker. The default departure threshold is two successful absent polls. Confirmation never extends the duration estimate: its lower bound is last sighting minus first sighting, and its upper bound is first absence minus the preceding absent poll. Baseline/resumed sessions have no known start and expose only the observed span. Known uptime-epoch changes also reset comparison; no reboot is inferred when uptime is unavailable. Missing/invalid reads never increment absence counters.

Departure payloads retain only selected last-device identity and session timing/evidence, so delayed delivery after reconnection cannot use the new session's duration or IP. A persistent emission marker prevents repeat departures even when the absence counter saturates. First upgraded snapshots start tracking without inventing sessions or replaying old absences. New/return delivery behavior and destination isolation remain intact.

`telegram.py` has a fixed HTTPS host and three allowed methods. Its TLS context is independent of the router; it never follows redirects or honors proxy environment variables. The token is loaded only by collector/explicit local setup/test commands, through a dedicated fixed-entry native Keychain reader by default. Its provisioner is a separate executable, and its decrypt ACL names only that reader. Gitignored Telegram metadata holds the chat ID and token source. Explicit legacy/file mode remains available; Keychain failures never trigger a file fallback. Pairing requires a private-chat message containing a random setup challenge from that same human sender. No webhook is installed and no router-control commands are accepted.

One pending message is attempted per collector loop, with global pacing and persisted exponential backoff. Requests are bounded; notification exceptions expose fixed codes. Alerts expire after 24 hours or ten unsuccessful attempts. Successful rows retain IDs/times/status; messages are composed from observation evidence and current nicknames rather than storing a second message copy. Evidence retention cascades outbox rows. Destination fingerprints prevent delivery of old pending rows to a newly paired bot/chat. Disable/setup cancels pending rows, preserving history. A send that succeeds remotely but fails before local acknowledgment may be retried; exactly-once delivery is not claimed.

The health endpoint returns only queue counts, safe error codes and timestamps. Optional Telegram alerts are the explicit external-data exception to local storage: device name, address, MAC, observation time and departure-session duration bounds leave the machine; raw logs, config and router credentials do not. See TELEGRAM.md.

## Public firmware catalog

`firmware.py` is separate from router transport and authentication. An opt-in daily guest catalog read runs after router collection/notification delivery under the collector's lock, one model per tick. A fixed public HTTPS endpoint uses system certificate validation; no router credentials, TLS exceptions, cookies, inventory or arbitrary redirects are involved. Migration 008 persists per-model selected catalog metadata, evidence references, scheduling and backoff; successful checks also enter retained observations. Failures preserve the last successful result while invalidating the current comparison. `/api/firmware` joins cached catalog data with router/satellite versions in one database read transaction. UI separates installed-version freshness, published-version freshness, and support lifecycle. [Details](FIRMWARE.md).
