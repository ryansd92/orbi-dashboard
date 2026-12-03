import signal
import threading
import time

from .browser import firefox_logs
from .parsing import (CollectionError, extract_log_html, parse_config, parse_devices,
                      parse_devices_extended, parse_info, parse_logs, parse_satellites, parse_traffic, parse_uptime, parse_wan)
from .store import Store, collector_lock
from .transport import RouterTransport, NETWORK_ERRORS, CONNECTION_HINTS

PARSERS = {"info": parse_info, "devices": parse_devices, "wan": parse_wan,
           "uptime": parse_uptime, "config": parse_config}
FATAL = {"credentials_missing", "authentication_failed", "tls_failed", "certificate_pin_mismatch", "connection_failed", "redirect_refused",
         "keychain_item_missing", "keychain_locked_or_access_denied", "keychain_operation_failed", "keychain_unavailable",
         "keychain_locked", "keychain_reader_authorization_required", "keychain_authorization_cancelled",
         "keychain_requires_macos", "keychain_helper_missing", "keychain_helper_permissions", "invalid_keychain_value",
         "network_access_denied"} | NETWORK_ERRORS


class Collector:
    def __init__(self, settings, store, transport_factory=RouterTransport):
        self.settings, self.store, self.transport_factory = settings, store, transport_factory
        self.stop = threading.Event()
        self.last_errors = 0
        self.last_failures = {}
        self.notifier = None

    def interval(self, group):
        if group == "logs":
            return self.settings.logs_interval
        if group in {"config", "traffic"}:
            return self.settings.config_interval
        return self.settings.status_interval

    def due(self, group, now):
        runs = self.store.db.execute("SELECT * FROM collection_runs WHERE group_name=? ORDER BY id DESC LIMIT 6", (group,)).fetchall()
        if not runs:
            return True
        failures = 0
        for run in runs:
            if run["status"] == "ok":
                break
            failures += 1
        delay = min(3600 * 6, self.interval(group) * 2**failures)
        if runs[0]["error"] in {"unsupported", "unexpected_schema", "endpoint_not_found", "unexpected_log_schema", "unexpected_satellite_schema", "incomplete_satellites"}:
            delay = max(delay, 3600)
        return now >= (runs[0]["finished_at"] or runs[0]["started_at"]) + delay

    def read(self, transport, group):
        s = self.settings
        if group == "devices" and s.devices_adapter == "extended":
            return parse_devices_extended(transport.read("devices_extended")), "soap"
        if group == "satellites":
            info = self.store.latest("info")
            router = info["data"] if info else {}
            return parse_satellites(transport.read("satellites"), router.get("model"), router.get("firmware")), "soap"
        if group == "logs" and s.logs_adapter == "firefox":
            return firefox_logs(s), "firefox"
        if group == "logs" and s.logs_adapter == "http":
            text = extract_log_html(transport.read_page(s.logs_path), s.logs_selector)
            return {"records": parse_logs(text, s.router_timezone, s.logs_newest_first)}, "http"
        if group == "traffic":
            enabled = transport.read("traffic_enabled").get("NewTrafficMeterEnable")
            if enabled == "0":
                raise CollectionError("traffic_meter_disabled")
            if enabled != "1":
                raise CollectionError("unexpected_schema")
            return parse_traffic(transport.read("traffic")), "soap"
        values = transport.read(group)
        if group == "logs":
            if "NewLogDetails" not in values:
                raise CollectionError("unexpected_schema")
            return {"records": parse_logs(values["NewLogDetails"], s.router_timezone, s.logs_newest_first)}, "soap"
        return PARSERS[group](values), "soap"

    def cycle(self, force=False):
        self.last_errors = 0
        self.last_failures = {}
        due = [g for g in self.settings.enabled if force or self.due(g, time.time())]
        # Ensure current firmware and reboot epoch are available to dependent observations.
        due.sort(key=lambda g: ["info", "uptime", "devices", "satellites", "wan", "logs", "traffic", "config"].index(g))
        transport = self.transport_factory(self.settings)
        authenticated, fatal, succeeded, network_failed = False, None, False, False
        for group in due:
            if self.stop.is_set():
                break
            started = time.time()
            run = self.store.run_start(group, started)
            obs, error = None, None
            try:
                if fatal:
                    raise CollectionError(fatal)
                if group == 'logs':
                    # Fail before requesting private router data if its key is unavailable.
                    self.store.prepare_log_encryption()
                needs_soap = group != "logs" or self.settings.logs_adapter == "soap"
                if needs_soap and not authenticated:
                    transport.login()
                    authenticated = True
                data, source = self.read(transport, group)
                obs = self.store.ingest(group, data, source)
                succeeded = True
            except CollectionError as exc:
                error = exc.code
                if error in FATAL:
                    fatal = error
                network_failed |= error in NETWORK_ERRORS
            except Exception:
                # Never log exception text: network libraries can embed sensitive payloads.
                error = "internal_collection_error"
            self.store.run_finish(run, group, started, obs, error)
            self.last_errors += int(error is not None)
            if error:
                self.last_failures[group] = error
        if succeeded or network_failed:
            self.store.record_reachability(succeeded, time.time())
        return bool(due)

    def run(self, once=False):
        with collector_lock(self.store.path.parent / "collector.lock"):
            from .notifications import Notifier
            self.notifier = Notifier(self.store, self.settings)
            self.store.recover()
            while not self.stop.is_set():
                from .internet import check_due as check_internet
                check_internet(self.store, self.settings)
                self.cycle(force=once)
                self.notifier.flush()
                from .firmware import check_due
                check_due(self.store, self.settings)
                self.store.prune(self.settings.retention_days)
                if once:
                    return
                self.stop.wait(5)


def serve_collector(settings, once=False):
    store = Store(settings.database)
    collector = Collector(settings, store)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: collector.stop.set())
    try:
        collector.run(once)
        if once:
            print(f"Collection pass finished: {collector.last_errors} failed capability read(s). Inspect: orbi capabilities")
            if collector.last_errors:
                for group, error in collector.last_failures.items():
                    print(f"  {group}: {error}")
                for error in sorted(set(collector.last_failures.values())):
                    if error in CONNECTION_HINTS:
                        print(CONNECTION_HINTS[error])
                raise SystemExit(1)
    finally:
        store.close()
