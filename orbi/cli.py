import argparse
import json
import os
from pathlib import Path
import sys
import time

from .config import load_settings
from .parsing import CollectionError
from .store import Store, collector_lock


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Read-only local Orbi monitoring")
    parser.add_argument("--config", help="Private TOML configuration path")
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect")
    collect.add_argument("--once", action="store_true", help="One small configured allowlist pass")
    api = commands.add_parser("serve")
    api.add_argument("--port", type=int, default=8840)
    demo = commands.add_parser("demo")
    demo.add_argument("--database", default=".local/demo.sqlite3")
    commands.add_parser("capabilities")
    telegram_setup = commands.add_parser('telegram-setup', help='Pair a Telegram bot locally; token stored in Keychain by default')
    telegram_setup.add_argument('--token-source', choices=['keychain', 'file'], default='keychain')
    telegram_setup.add_argument('--replace-token', action='store_true', help='Explicitly rotate an existing Telegram Keychain token')
    commands.add_parser('telegram-authorize', help='Approve the fixed Telegram token reader locally')
    commands.add_parser('telegram-test', help='Send one fixed test message to the paired private chat')
    commands.add_parser('telegram-status', help='Show alert queue and delivery health without secrets')
    commands.add_parser("logs-setup", help="Create/authorize a dedicated Keychain encryption key and enable encrypted SOAP logs")
    cleanup = commands.add_parser('logs-cleanup', help='Remove historical routine DHCP messages locally, preserving address changes')
    cleanup.add_argument('--confirm', action='store_true', help='Confirm permanent removal from current stored history')
    commands.add_parser("inspect-web", help="Read configured page; output safe path inventory only")
    provision = commands.add_parser("keychain-provision", help="Hidden local prompt; store only the Orbi credential")
    provision.add_argument("--replace", action="store_true", help="Explicitly rotate the existing Orbi credential")
    commands.add_parser("credential-check", help="Check the configured credential source without printing its value")
    commands.add_parser("connection-check", help="Check router TLS and the configured certificate policy without credentials or HTTP requests")
    commands.add_parser("credential-authorize", help="Approve this Orbi reader in a local macOS prompt, then verify background access")
    commands.add_parser("trust-certificate", help="Locally enter the router SHA-256 fingerprint verified in Firefox")
    verify = commands.add_parser("verify", help="Compare an observation with locally normalized UI evidence")
    verify.add_argument("--observation", type=int, required=True)
    verify.add_argument("--ui-json", required=True, help="Local file with the same normalized data schema")
    verify.add_argument("--page", required=True, help="Reviewed UI page path, no query string")
    args = parser.parse_args()
    try:
        if args.command == 'telegram-setup':
            from .telegram import setup
            setup(args.config, args.token_source, args.replace_token)
            return
        if args.command == 'logs-setup':
            from .log_crypto import setup_logs
            setup_logs(args.config)
            return
        if args.command == "trust-certificate":
            from .provision import trust_certificate
            trust_certificate(args.config)
            return
        if args.command == "keychain-provision":
            from .provision import keychain_provision
            keychain_provision(args.config, args.replace)
            return
        if args.command == "demo":
            from .demo import seed_demo
            seed_demo(args.database)
            print("Synthetic demo database ready. No router contacted.")
            return
        s = load_settings(args.config)
        if args.command == 'telegram-authorize':
            from .telegram_keychain import authorize
            authorize()
            print('Telegram token reader authorized; separate noninteractive check passed.')
        elif args.command == 'telegram-test':
            from .telegram import TelegramClient, load_credentials
            from .notifications import put
            with collector_lock(Path(s.database).parent / 'collector.lock'):
                TelegramClient(*load_credentials(s)).send('Orbi Observer test: Telegram delivery works. Device alerts will start after the collector establishes its first baseline.')
                store = Store(s.database)
                try:
                    with store.db:
                        put(store, 'telegram_next_attempt_at', 0)
                        put(store, 'telegram_health', {'at': time.time(), 'error': None, 'test': True})
                finally:
                    store.close()
            print('Telegram test message delivered. Start make dev in your terminal.')
        elif args.command == 'telegram-status':
            from .notifications import notification_health
            store = Store(s.database)
            try:
                print(json.dumps(notification_health(store, s.telegram_enabled), indent=2))
            finally:
                store.close()
        elif args.command == 'logs-cleanup':
            if not args.confirm:
                raise CollectionError('logs_cleanup_requires_confirm')
            from .log_cleanup import cleanup_dhcp
            with collector_lock(Path(s.database).parent / 'collector.lock'):
                store = Store(s.database)
                try:
                    result = cleanup_dhcp(store)
                    store.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                    store.db.execute('VACUUM')
                    store.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                    print(f"Removed {result['removed']} routine DHCP events; preserved {result['ip_changes']} address changes.")
                finally:
                    store.close()
        elif args.command == "connection-check":
            from .transport import RouterTransport
            print(f"Checking https://{s.router_host}:{s.router_port} with TLS mode {s.tls_mode}. No credentials or HTTP requests.", flush=True)
            connection = RouterTransport(s).connection()
            connection.close()
            print("Router TLS connection succeeded under the configured certificate policy.")
        elif args.command == "credential-authorize":
            from .credentials import authorize_reader
            if s.password_source != "keychain":
                raise CollectionError("keychain_not_selected")
            print("Approve orbi-keychain access to the Orbi Observer router password in the macOS dialog.", flush=True)
            print("If offered, choose Always Allow for this reader and this item. Enter your Mac login password only in the macOS dialog.", flush=True)
            authorize_reader()
            print("Orbi reader authorized. A separate check confirmed access without prompts. No password displayed.")
        elif args.command == "credential-check":
            from .credentials import invoke, router_password
            if s.password_source == "keychain":
                invoke("check")
                print("Orbi Keychain credential is accessible. No password displayed.")
            else:
                router_password(s)
                print("Local-file credential is configured. No password displayed.")
        elif args.command == "collect":
            from .collector import serve_collector
            serve_collector(s, args.once)
        elif args.command == "serve":
            import uvicorn
            from .api import create_app
            uvicorn.run(create_app(s), host="127.0.0.1", port=args.port, access_log=False)
        elif args.command == "inspect-web":
            from .browser import firefox_logs
            with collector_lock(Path(s.database).parent / "collector.lock"):
                print(json.dumps(firefox_logs(s, inspect=True), indent=2))
        elif args.command == "verify":
            from .transport import readonly_page
            readonly_page(args.page)
            with collector_lock(Path(s.database).parent / "collector.lock"):
                store = Store(s.database)
                obs = store.decode(store.db.execute("SELECT * FROM observations WHERE id=?", (args.observation,)).fetchone())
                if not obs or obs["demo"] or obs["source"] not in {"soap", "http", "firefox"} or obs["kind"] not in {"info", "devices", "satellites", "wan", "config", "traffic", "uptime", "logs"}:
                    raise CollectionError("invalid_verification_observation")
                evidence = json.loads(Path(args.ui_json).read_text())
                expected = {k: v for k, v in obs["data"].items() if k not in {"epoch", "deduplication", "new_events"}}
                if evidence != expected:
                    raise CollectionError("ui_comparison_mismatch")
                info = store.latest("info")
                if not info or not obs["firmware"] or info["data"].get("firmware") != obs["firmware"]:
                    raise CollectionError("firmware_not_current")
                with store.db:
                    verification = store.add_observation("verification", {"observation_id": obs["id"], "page": args.page, "matched_fields": sorted(expected)}, "manual_ui_comparison", time.time(), obs["firmware"])
                    store.db.execute("UPDATE capabilities SET state='verified',verified_firmware=?,detail=?,observation_id=? WHERE name=?",
                                     (obs["firmware"], f"Compared with local admin UI; evidence observation {verification}.", obs["id"], obs["kind"]))
                store.close()
                print("UI comparison matched; verification evidence recorded locally.")
        else:
            store = Store(s.database)
            print(json.dumps([dict(r) for r in store.db.execute("SELECT name,state,detail,checked_at FROM capabilities")], indent=2))
            store.close()
    except CollectionError as error:
        print(f"Orbi: {error.code}", file=sys.stderr)
        from .transport import CONNECTION_HINTS
        if error.code in CONNECTION_HINTS:
            print(CONNECTION_HINTS[error.code], file=sys.stderr)
        if args.command.startswith('telegram-'):
            hints = {
                'collector_already_running': 'Stop make dev with Ctrl+C, then rerun this command. No service was stopped automatically.',
                'telegram_pairing_message_not_found': 'Send the exact /start code to your dedicated bot in a private chat, then rerun telegram-setup for a fresh code.',
                'telegram_updates_conflict': 'Use a dedicated bot without an existing webhook or another getUpdates consumer.',
                'telegram_unauthorized': 'Check the bot token from BotFather; rerun telegram-setup locally.',
                'telegram_forbidden': 'Open your bot in Telegram and unblock/start it, then rerun telegram-test.',
                'telegram_credentials_permissions': 'The telegram.json file must be a regular private file with mode 0600; do not share its contents.',
                'telegram_credentials_unavailable': 'Run telegram-setup locally before testing delivery.',
                'telegram_device_collection_required': 'Device collection must be enabled in config.local.toml before setting up device alerts.',
                'telegram_keychain_helper_missing': 'Build the dedicated helpers: .venv/bin/python scripts/build_telegram_keychain.py',
                'telegram_keychain_reader_authorization_required': 'Run .venv/bin/orbi telegram-authorize in your terminal, then restart the collector yourself.',
                'telegram_keychain_locked': 'Unlock your login Keychain locally, then retry and restart the collector yourself.',
                'telegram_keychain_token_differs_use_replace_token': 'The existing item contains a different token. Use telegram-setup --replace-token only if you intend to rotate it.',
            }
            if error.code in hints:
                print(hints[error.code], file=sys.stderr)
        if args.command == 'logs-setup' or error.code.startswith('log_key_'):
            print('Keep make dev stopped and run .venv/bin/orbi logs-setup in your own terminal for log-key setup.')
        elif error.code in {"keychain_reader_authorization_required", "keychain_locked_or_access_denied"}:
            print("Run .venv/bin/orbi credential-authorize in your own terminal to approve the Orbi reader.", file=sys.stderr)
        elif error.code == "keychain_locked":
            print("Unlock your login Keychain in Keychain Access, then rerun credential-check.", file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        # Configuration parsing can echo lines containing passwords; never print raw errors.
        print("Orbi: local_setup_error (check config syntax, permissions and dependencies)", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
