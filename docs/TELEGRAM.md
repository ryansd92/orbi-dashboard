# Telegram device alerts

Optional alerts run inside the independent scheduled collector. No dashboard tab, browser session, Codex chat, inbound port, webhook or public dashboard is needed. No Telegram commands can control the router.

## Set up on this Mac

1. Open the official [@BotFather](https://t.me/BotFather) in Telegram and send `/newbot`. Choose a name and an available username ending in `bot`. Use a dedicated bot for Orbi Observer. Keep its token private; do not paste it into chat, a browser URL, shell arguments or source code. [Telegram's introduction](https://core.telegram.org/bots#how-do-i-create-a-bot) explains bot creation and that users initiate conversations with bots.
2. Build the dedicated helpers with `.venv/bin/python scripts/build_telegram_keychain.py` (or `make keychain`). Stop your running `make dev` with **Ctrl+C**. From this repository run:

   ```bash
   .venv/bin/orbi telegram-setup
   ```

3. Paste the token into the hidden terminal prompt. Setup verifies the bot and prints a one-time `/start CODE` message. Open the bot's chat in Telegram, send that exact message, then return to the terminal and press Enter. The code binds setup to the matching private chat; it never chooses the first arbitrary person who messaged your bot. Setup then provisions the dedicated Keychain item. Approve **orbi-telegram-keychain** for **Orbi Observer — Telegram bot token** in the macOS dialog; choose **Always Allow** if offered. Enter your Mac password only in that dialog. A separate noninteractive read must succeed before setup reports success.
4. Send the explicit test, then start your services:

   ```bash
   .venv/bin/orbi telegram-test
   make dev
   ```

The first successful device snapshot establishes a quiet baseline. It does not notify you about all existing devices. For an installed launchd collector, stop/start that collector instead of running a second one; the same setup commands and existing working directory apply.

The bot token is stored in the login Keychain item with service `local.orbi-observer.telegram`, account `bot-token`, label **Orbi Observer — Telegram bot token**. The fixed-entry native reader `orbi-telegram-keychain` has read/decrypt access to that item; it accepts no arbitrary service/account selectors, cannot enumerate items and contains no add/update commands. A separate attended provisioner creates or explicitly rotates the item. Python receives the token through an anonymous pipe in memory, never a command argument or environment variable. The existing router-password and log-encryption helpers are unchanged.

The private `.local/telegram.json` file now stores only `token_source = keychain` and the paired chat ID (in JSON syntax); it is still gitignored and mode `0600`. With a custom database path, its parent directory is used. Keychain mode refuses files containing a plaintext token and never falls back to file storage on Keychain failure. The frontend and health API never read or return the token.

For an existing file-based setup, stop the collector and rerun `telegram-setup`. After verified Keychain storage and authorization, setup atomically replaces the current file with token-free metadata; if authorization fails, the old configuration remains recoverable. This removes the token from the active file, not old backups or filesystem snapshots. Re-pairing cancels pending alerts and creates a quiet baseline. An existing different Keychain token is never overwritten without `telegram-setup --replace-token`.

If a helper rebuild requires fresh approval, run `.venv/bin/orbi telegram-authorize` in your terminal. On a non-Mac system, explicit `telegram-setup --token-source file` remains available and stores the token in an owner-only local file. Existing file-mode installations continue working until explicitly migrated; new setups default to Keychain and do not silently select file storage. `telegram.example.json` illustrates token-free Keychain metadata.

## What triggers an alert

- **New device observed:** a MAC not previously in the saved inventory appears after notification baselining.
- **Device returned to Orbi's list:** a known MAC appears after at least one successful device snapshot omitted it. It is not an exact physical reconnection timestamp.
- **Device disconnected (Orbi report):** a device observed in an ongoing session is omitted by two consecutive successful complete snapshots (configurable). The message includes the local nickname, last IP/MAC, estimated duration, last sighting, first absence, confirmation time, and supporting observation IDs. This means Orbi stopped listing the device; it is not an independent connectivity test.
- Repeated connected-device polls and DHCP renewals do not alert. Failed reads do not count as absences. A gap longer than 2.5 status intervals, a changed source/adapter/firmware or unobserved collection history resets return comparison and departure-session tracking. A known reboot epoch change also resets tracking when uptime collection is available. Truly new MACs can still alert after a gap.
- MAC randomization may make an existing physical device look new. A new device is not labeled malicious.

At the default two-minute device interval, detection follows the next successful device poll plus Orbi's own reporting delay. To require two consecutive absent snapshots before a return alert, set `telegram_return_after_misses = 2` in the private TOML and restart the collector. The default is `1`; supported values are 1–10.

Departure confirmation defaults to `telegram_disconnect_after_misses = 2` (1–10 allowed). With two-minute device polling, this usually means 2–4 minutes after disappearance, plus Orbi's reporting delay. Confirmation delay is **not added to the session duration**: the end is bounded by the last sighting and the first missing report. A single missed report followed by a return does not send a departure at the default threshold; existing return alerts keep their separately configured threshold.

When both arrival and departure were observed, duration is reported as a range. For example, absent at 12:00, first listed at 12:02, last listed at 12:30 and first missing at 12:32 gives **28m–32m**. The later confirmation poll does not extend that estimate. For a device already present at startup or after a collection gap, the message reports only the span we observed and says the connection start is unknown. A single baseline sighting has unknown duration. Brief disconnects between successful polls remain undetectable.

Migration 007 adds persistent notification sessions and an immutable departure payload in the delivery queue. Normal restarts preserve continuity when the next comparable poll is within 2.5 intervals; longer gaps, changed firmware/source/adapter, known reboot epochs, and intervening observations without notification tracking reset the session. Retries keep the original departure timing and last IP even if the device reconnects; the current local nickname is used when sending. Repeat missing polls do not emit duplicate departure events.

Existing Telegram setups need only a collector restart; no new token, Keychain approval or pairing is needed. The first upgraded observation starts session tracking for currently listed devices. Devices already absent are not retrospectively announced as disconnected. Short sessions whose first and only sighting occurs before the upgrade cannot be reconstructed. Disabled/demo behavior and delivery retry limits are unchanged.

Alerts contain the current local nickname (or router name), observed IP, MAC, UTC collection time, alert ID and observation ID; departure alerts also include session timing and duration bounds. **These selected device details leave the Mac and go to Telegram.** Raw router logs, configuration snapshots, router credentials and encryption keys are never included. Messages use plain text with previews disabled. Observation IDs let you locate the underlying record in the local dashboard; no inaccessible localhost link is sent to your phone.

## Delivery and recovery

Pending alerts persist in SQLite and survive restarts. One attempt is made per collector loop, with a minimum five-second global interval. Temporary failures retry with exponential backoff; Telegram's `retry_after` can extend the delay. Authentication/forbidden failures back off for six hours. Alerts stop retrying after ten attempts or expire after 24 hours, whichever happens first. These outcomes are visible in **Collector → Telegram device alerts** and:

```bash
.venv/bin/orbi telegram-status
```

This uses Telegram's HTTPS [Bot API](https://core.telegram.org/bots/api), with ordinary validated TLS isolated from router TLS settings, no redirects/proxies, an eight-second socket timeout, an eight-second response-body deadline and a 1 MiB response cap. Raw responses and exceptions are never logged; failures expose fixed error codes only.

There is no exactly-once guarantee: if Telegram accepts a message and the connection drops or the process exits before the local success commit, a retry can duplicate it. Duplicate deliveries have the same alert ID. Restoring an older database backup can also replay alerts. Changing the paired bot/chat or rerunning setup cancels old pending alerts and starts a fresh baseline; it does not send old events to a new recipient.

To disable alerts, set `telegram_enabled = false` and restart the collector. That cancels pending alerts when the collector starts. Device history collection continues. Re-enabling establishes a quiet baseline rather than replaying changes from the disabled period.

## Troubleshooting

- `collector_already_running`: stop the existing collector in your terminal before setup/testing. The commands never stop it for you.
- `telegram_pairing_message_not_found`: use a dedicated bot and send the exact setup code in its private chat. Rerunning setup produces a fresh code. Setup examines up to 100 pending message updates and does not clear old updates automatically.
- `telegram_updates_conflict`: the bot already has a webhook or another update consumer. Use a dedicated bot; setup does not delete webhooks.
- `telegram_unauthorized`: obtain the correct token from BotFather and rerun setup locally. Never share the token as a diagnostic.
- `telegram_forbidden`: unblock/start the bot in Telegram, stop the collector and run `telegram-test`.
- `telegram_credentials_permissions`: the private file must not be a symlink and must have owner-only permissions (`chmod 600 .local/telegram.json`).
- `telegram_keychain_reader_authorization_required`: run `orbi telegram-authorize` locally, then restart the collector yourself.
- `telegram_keychain_locked`: unlock your login Keychain locally, then restart the collector.
- A missing/unreadable credential file or unavailable Keychain token disables delivery for that collector process. Fix provisioning and restart. Notification failure does not turn failed router reads into connectivity events.

The Mac must be awake and the collector running to observe changes. It cannot reconstruct devices that join and leave entirely between successful polls or during sleep. Demo mode never loads Telegram credentials or sends messages.
