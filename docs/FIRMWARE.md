# Firmware versions and vendor support

The **Firmware** view compares the installed versions already reported by Orbi with NETGEAR's public download-center catalog. It shows the router and each satellite separately, with installed-version evidence, catalog evidence, source links, last successful verification, next scheduled check, and failures. The Overview links to it and highlights hardware marked end of service.

An installed version matching the latest published release does **not** establish ongoing security support or absence of vulnerabilities. NETGEAR's `EOLStatus: true` is displayed as **End of service**, matching the public product page's message that no additional firmware updates are planned. `false` means only **Not marked end of service**, not a promise of support duration. This is not a CVE scanner.

## Enable

In the existing private `config.local.toml`, preserve other settings and add:

```toml
firmware_checks_enabled = true
firmware_check_interval = 86400
```

Then restart the processes in your own terminal with **Ctrl+C**, then `make dev`. For an installed unattended collector, restart it using your existing service manager. The default for a new installation is disabled, because this feature makes external requests. This home's configuration has been opted in at the user's request.

The independent collector performs these checks even without a dashboard/browser/LLM session. It makes at most one public request per collector tick, sharing the existing collector lock. The two RBW30 satellites share a single catalog request. The first successful collection ticks populate both models, then check daily. `collect --once` performs at most one due model check; it does not force a fresh catalog check each time. Accepted intervals are 1–7 days. Failures retry after 1, 2, 4, 8, 16, then 24 hours, capped at 24 hours. Scheduling survives restarts; a reserved but interrupted attempt is labeled failed until the retry succeeds.

No router update action, firmware download, installation, configuration change, or Telegram message is performed. Only the model identifier and locale are sent to NETGEAR (NETGEAR also sees the connection's public IP as with any HTTPS request). MACs, device names, private IPs, credentials and cookies are not sent. No new credential is needed. Browser refresh reads only the local database; source links open externally only when clicked.

## Verified public integration — December 2, 2026

The product pages are JavaScript applications. A plain HTML fetch does not contain their download listings. An isolated headless Firefox session was used to observe the public page's **read-only guest** `getProductDetailSection` request. Replaying that exact request directly with standard validated HTTPS and no browser session/cookies succeeds for both reviewed models:

| Model | Latest flag on release | Public support status | Source |
| --- | --- | --- | --- |
| RBR40 | V2.7.6.6 | End of service | [NETGEAR listing](https://www.netgear.com/support/product/rbr40), [release notes](https://kb.netgear.com/000070458/) |
| RBW30 | V2.6.2.6 | End of service | [NETGEAR listing](https://www.netgear.com/support/product/rbw30), [release notes](https://kb.netgear.com/000063875) |

These match the versions in this installation's previously collected router/satellite reports. This feature added no router probes. Satellite firmware remains router-reported, not independently compared on its own administration page.

NETGEAR's [June 2026 security advisory](https://kb.netgear.com/000070811/June-2026-NETGEAR-Security-Advisory), updated November 4, also identifies RBR40 as EoS and recommends retiring EoS devices. Its fixed-version table is a patch threshold, **not** a latest-release catalog; the checker does not treat it as one or claim the installed firmware is affected merely because the model appears there.

## Adapter and limits

`orbi/firmware.py` POSTs only to the fixed `www.netgear.com` public guest download-center endpoint with the page-observed Salesforce class ID and method. POST is the site's read-only query format. It uses a new standard TLS context, 8-second socket timeouts, a 16-second read budget, and a 1 MB response cap, without redirects, cookies, authentication, or router TLS exceptions. The short request can delay the following collector tick; requests are not concurrent with router reads.

The class ID is an unofficial website implementation detail. If it changes, or NETGEAR changes/blocks the schema, the checker shows an error and retries with backoff. It never guesses alternative methods. Only RBR40 and RBW30 are reviewed; other models stay unverified. The parser requires an exact model match, successful response metadata, a boolean support flag, and exactly one English firmware record explicitly marked `LatestVersion: true`. Wrong-model, ambiguous, beta/unrecognized versions and missing markers fail closed. ZIP names, historical sort order and numerically highest versions are not used to infer latest. Links retained are restricted to official product pages and numeric NETGEAR KB URLs.

Numeric four-component versions are compared component by component. An installed version newer than the published listing is labeled as such, never recommended for downgrade. Failed/disabled checks, catalog data older than two check intervals, future timestamps, missing/unrecognized firmware, absent satellites, or installed observations older than 2.5 status intervals yield **Version check unknown**. Previous catalog values remain visible as **last known** with their original timestamp; errors never overwrite them with invented zeros or an up-to-date claim.

Migration 008 creates `firmware_catalog`, one row per model, holding selected public data and persistent scheduling/health fields. Each successful check also creates an ordinary timestamped observation (`kind=firmware_catalog_RBR40` or `firmware_catalog_RBW30`, `source=netgear_public_catalog`) under existing history retention. Public metadata is not encrypted; private log encryption is unchanged. API `/api/firmware` reads the installed nodes and cached catalog within one SQLite snapshot. Example selected data:

```json
{
  "model": "RBR40",
  "latest_version": "V2.7.6.6",
  "support_status": "end_of_service",
  "source_url": "https://www.netgear.com/support/product/rbr40",
  "release_notes_url": "https://kb.netgear.com/000070458/",
  "adapter": "netgear-public-download-center-v1"
}
```

Tests use synthetic reduced public JSON and block network access. Demo mode seeds explicitly simulated catalog observations and never fetches NETGEAR. Parser/schema errors, model mismatch, version comparison, stale/absent nodes, TLS/redirect/body limits, scheduling/restarts/backoff/recovery, API privacy, and independence from router authentication failures are covered. Firefox smoke checks cover the view, scoped evidence, dark/light themes, and mobile overflow. Long-running live scheduling and future vendor schema changes remain unverified until observed.
