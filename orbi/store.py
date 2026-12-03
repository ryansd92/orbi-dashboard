from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import sqlite3
import statistics
import time
import uuid
import hashlib

from .parsing import CollectionError, config_diff, counter_rate, log_overlap

CAPABILITIES = {
    "internet": "Opt-in IPv4 ICMP checks from collector to Cloudflare 1.1.1.1 and Google 8.8.8.8; not router WAN status.",
    "info": "Model and firmware via DeviceInfo.GetInfo; requires UI comparison.",
    "devices": "Basic attached devices; MAC identity can change through randomization.",
    "wan": "WAN connection state, not an independent Internet reachability test.",
    "uptime": "Read-only GetSysUpTime; format needs firmware verification.",
    "logs": "SOAP or locally reviewed HTTP/Firefox page. Only enabled router log categories exist.",
    "traffic": "Traffic Meter must already be enabled; units require UI validation.",
    "config": "Allowlisted LAN IP, subnet, DHCP flag; partial snapshots never imply deletion.",
    "satellites": "GetAllSatellites: identity, firmware, parent and backhaul. Names, IPs, parent, band and Good status compared with the RBR40 V2.7.6.6 UI; other values are reported, not independently verified. Signal units unknown.",
    "port_mappings": "Untested. Requires reviewed response and parser before collection.",
    "throughput": "Untested. No validated cumulative WAN byte counters on this router yet.",
    "per_device_usage": "Unavailable in this implementation. Risky QoS probes are excluded; link rate is not usage.",
}


def decode(row):
    if row is None:
        return None
    result = dict(row)
    if "data" in result:
        result["data"] = json.loads(result["data"])
    return result


class Store:
    def __init__(self, path, demo=False, log_cipher=None):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=10)
        self.path.chmod(0o600)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=10000")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version TEXT PRIMARY KEY)")
        for file in sorted((Path(__file__).parent / "migrations").glob("*.sql")):
            if not self.db.execute("SELECT 1 FROM schema_migrations WHERE version=?", (file.name,)).fetchone():
                self.db.executescript("BEGIN IMMEDIATE;\n" + file.read_text() +
                                     f"\nINSERT OR IGNORE INTO schema_migrations VALUES ('{file.name}');\nCOMMIT;")
        mode = "demo" if demo else "live"
        existing = self.db.execute("SELECT value FROM metadata WHERE key='mode'").fetchone()
        if existing and existing[0] != mode:
            self.db.close()
            raise CollectionError("database_mode_mismatch")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO metadata VALUES ('mode', ?)", (mode,))
            for name, detail in CAPABILITIES.items():
                self.db.execute("INSERT OR IGNORE INTO capabilities(name,state,detail) VALUES (?,?,?)",
                                (name, "excluded" if name == "per_device_usage" else "untested", detail))
        self.demo = demo
        self.notification_destination = None
        self.notification_interval = 120
        self.notification_return_after_misses = 1
        self.notification_disconnect_after_misses = 2
        from .log_crypto import LogCipher
        self.log_cipher = log_cipher or LogCipher()

    def log_context(self, kind, identifier):
        row = self.db.execute("SELECT value FROM metadata WHERE key='log_encryption_id'").fetchone()
        if not row:
            raise CollectionError('log_encryption_not_initialized')
        return f'orbi-logs-v1:{row[0]}:{kind}:{identifier}'

    def prepare_log_encryption(self):
        if self.demo:
            return
        # Refuse legacy plaintext rather than claiming a rewrite removes old WAL,
        # backups, or filesystem snapshots. This installation has no legacy logs.
        legacy = self.db.execute("SELECT 1 FROM observations WHERE kind='logs' AND json_extract(data,'$.encrypted_log') IS NULL LIMIT 1").fetchone()
        legacy_events = self.db.execute("SELECT 1 FROM events WHERE message NOT LIKE 'orbi-log:v1:%' LIMIT 1").fetchone()
        if legacy or legacy_events:
            raise CollectionError('plaintext_logs_require_offline_migration')
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO metadata VALUES ('log_encryption_id',?)", (str(uuid.uuid4()),))
            check = self.db.execute("SELECT value FROM metadata WHERE key='log_key_check'").fetchone()
            context = self.log_context('key-check', 0)
            if check:
                if self.log_cipher.decrypt(check[0], context) != {'purpose': 'router-logs'}:
                    raise CollectionError('log_decryption_failed')
            else:
                check = self.log_cipher.encrypt({'purpose': 'router-logs'}, context)
                self.db.execute("INSERT INTO metadata VALUES ('log_key_check',?)", (check,))

    def decode(self, row):
        result = decode(row)
        if result and result.get('kind') == 'logs' and isinstance(result.get('data'), dict):
            if 'encrypted_log' in result['data']:
                result['data'] = self.log_cipher.decrypt(result['data']['encrypted_log'], self.log_context('observation', result['id']))
            elif not self.demo:
                raise CollectionError('plaintext_logs_require_offline_migration')
        if result and 'message' in result and not self.demo:
            payload = self.log_cipher.decrypt(result['message'], self.log_context('event', result['id']))
            result['message'] = payload['message'] if isinstance(payload, dict) else payload
            if isinstance(payload, dict) and payload.get('change'):
                result['change'] = payload['change']
        elif result and 'message' in result and self.demo and result['message'].startswith('{"log_payload":'):
            payload = json.loads(result['message'])['log_payload']
            result['message'] = payload['message']
            result['change'] = payload.get('change')
        return result

    def log_fingerprints(self, records):
        return [{'fingerprint': hashlib.sha256(r['message'].encode()).hexdigest() if self.demo
                 else self.log_cipher.fingerprint(r['message'])} for r in records]

    def read_log_checkpoint(self):
        row = self.db.execute("SELECT value FROM metadata WHERE key='log_checkpoint'").fetchone()
        if not row:
            return None
        return json.loads(row[0]) if self.demo else self.log_cipher.decrypt(row[0], self.log_context('checkpoint', 0))

    def write_log_checkpoint(self, value):
        payload = json.dumps(value) if self.demo else self.log_cipher.encrypt(value, self.log_context('checkpoint', 0))
        self.db.execute("INSERT INTO metadata VALUES('log_checkpoint',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (payload,))

    def encode_event(self, event, identifier):
        payload = {'message': event['message'], 'change': event.get('change')}
        if self.demo:
            return json.dumps({'log_payload': payload}) if event.get('change') else event['message']
        return self.log_cipher.encrypt(payload, self.log_context('event', identifier))

    def close(self):
        self.db.close()

    def latest(self, kind):
        return self.decode(self.db.execute("SELECT * FROM observations WHERE kind=? ORDER BY at DESC,id DESC LIMIT 1", (kind,)).fetchone())

    def add_observation(self, kind, data, source, at, firmware=None):
        encrypted = kind == 'logs' and not self.demo
        identifier = self.db.execute("INSERT INTO observations(at,kind,source,firmware,data,demo) VALUES(?,?,?,?,?,?)",
                               (at, kind, source, firmware, '{}' if encrypted else json.dumps(data, sort_keys=True, allow_nan=False), self.demo)).lastrowid
        if encrypted:
            value = self.log_cipher.encrypt(data, self.log_context('observation', identifier))
            self.db.execute('UPDATE observations SET data=? WHERE id=?', (json.dumps({'encrypted_log': value}), identifier))
        return identifier

    def finding(self, kind, title, detail, obs, at, previous=None):
        self.db.execute("INSERT INTO findings(at,kind,title,detail,observation_id,previous_observation_id) VALUES(?,?,?,?,?,?)",
                        (at, kind, title, detail, obs, previous))

    def capability(self, name, state, detail, at, obs=None):
        self.db.execute("UPDATE capabilities SET state=?,detail=?,checked_at=?,observation_id=?,verified_firmware=NULL WHERE name=?",
                        (state, detail, at, obs, name))

    def ingest(self, kind, data, source, at=None):
        if kind == 'logs':
            self.prepare_log_encryption()
        at = at if at is not None else time.time()
        previous = self.latest(kind)
        info = self.latest("info")
        firmware = data.get("firmware") if kind == "info" else info["data"].get("firmware") if info else None
        with self.db:
            if kind == "logs":
                from .log_policy import filter_fresh
                uptime = self.latest("uptime")
                epoch = uptime['data'].get('epoch') if uptime else None
                checkpoint = self.read_log_checkpoint()
                if checkpoint is None and previous and previous['data'].get('retention_policy') != 'changes-v1':
                    # Upgrade continuity without re-emitting the old router buffer.
                    old = previous['data']['records']
                    _, leases, _ = filter_fresh(old, {}, previous['at'])
                    checkpoint = {'fingerprints': self.log_fingerprints(old), 'leases': leases, 'epoch': previous['data'].get('epoch')}
                if not checkpoint or checkpoint.get('epoch') != epoch:
                    checkpoint = {'fingerprints': [], 'leases': {}, 'epoch': epoch}
                fingerprints = self.log_fingerprints(data['records'])
                unseen, quality = log_overlap(checkpoint['fingerprints'], fingerprints)
                new_records = data['records'][len(fingerprints)-len(unseen):]
                fresh, leases, suppressed = filter_fresh(new_records, checkpoint['leases'], at)
                updated = {'fingerprints': fingerprints, 'leases': leases, 'epoch': epoch}
                if updated != checkpoint or self.read_log_checkpoint() is None:
                    self.write_log_checkpoint(updated)
                data = {**data, 'records': fresh, 'epoch': epoch, 'deduplication': quality,
                        'new_events': len(fresh), 'router_record_count': len(fingerprints),
                        'new_records_seen': len(new_records), 'suppressed': suppressed, 'retention_policy': 'changes-v1'}
            if kind == "uptime":
                reboot = previous and data["uptime_seconds"] < previous["data"]["uptime_seconds"]
                data["epoch"] = at if not previous or reboot else previous["data"]["epoch"]
            if kind == "counters":
                if not self.demo:
                    raise CollectionError("counter_source_not_validated")
                for direction in ("rx", "tx"):
                    old = {"at": previous["at"], "epoch": previous["data"]["epoch"], "bytes": previous["data"][direction]} if previous else None
                    data[direction + "_rate"] = counter_rate(old, {"at": at, "epoch": data.get("epoch"), "bytes": data.get(direction)})
            obs = self.add_observation(kind, data, source, at, firmware)
            if kind in CAPABILITIES:
                cap = self.db.execute("SELECT state,verified_firmware FROM capabilities WHERE name=?", (kind,)).fetchone()
                state = "simulated" if self.demo else "supported_unverified"
                same_schema = kind not in {"devices", "satellites"} or bool(previous and previous["data"].get("adapter") == data.get("adapter"))
                if cap and cap["state"] == "verified" and cap["verified_firmware"] == firmware and firmware and same_schema:
                    self.db.execute("UPDATE capabilities SET checked_at=?,observation_id=? WHERE name=?", (at, obs, kind))
                else:
                    detail = CAPABILITIES[kind]
                    if kind == "devices" and data.get("adapter") == "GetAttachDevice2":
                        detail = "Extended attached devices: Orbi-reported model, type, brand and connection-point MAC. Router labels are not independently verified hardware identities."
                    self.capability(kind, state, detail, at, obs)
            if kind == "info" and previous and data.get("firmware") != previous["data"].get("firmware"):
                self.db.execute("UPDATE capabilities SET state='supported_unverified',verified_firmware=NULL WHERE state='verified'")
                if data.get("firmware") and previous["data"].get("firmware"):
                    self.finding("configuration", "Firmware version changed", json.dumps(config_diff(previous["data"], data)), obs, at, previous["id"])
            if kind == "devices":
                if not data.get("complete"):
                    raise CollectionError("incomplete_devices")
                from .notifications import observe_devices
                observe_devices(self, obs, previous, data, source, firmware, at)
                self.db.execute("UPDATE devices SET present=0")
                for device in data["devices"]:
                    known = self.db.execute("SELECT mac FROM devices WHERE mac=?", (device["mac"],)).fetchone()
                    if not known:
                        self.finding("new_device", "New device observed", f"{device['name'] or 'Unnamed device'} · {device['mac']}. New does not imply unsafe.", obs, at)
                    self.db.execute("""INSERT INTO devices VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(mac) DO UPDATE SET
                        name=excluded.name,ip=excluded.ip,connection=excluded.connection,link_rate_mbps=excluded.link_rate_mbps,
                        last_seen=excluded.last_seen,present=1,locally_administered_mac=excluded.locally_administered_mac""",
                        (device["mac"], device.get("name"), device.get("ip"), device.get("connection"), device.get("link_rate_mbps"), at, at, 1, device.get("locally_administered_mac", False)))
                    if "router_details" in device:
                        details = device["router_details"]
                        self.db.execute("""INSERT INTO device_details VALUES(?,?,?,?,?,?,?,?,?)
                            ON CONFLICT(mac) DO UPDATE SET model=excluded.model,type=excluded.type,brand=excluded.brand,
                            name_user_set=excluded.name_user_set,model_user_set=excluded.model_user_set,
                            type_user_set=excluded.type_user_set,observed_at=excluded.observed_at,observation_id=excluded.observation_id""",
                            (device["mac"], details.get("model"), details.get("type"), details.get("brand"),
                             details.get("name_user_set"), details.get("model_user_set"), details.get("type_user_set"), at, obs))
            if kind == "satellites":
                if not data.get("complete"):
                    raise CollectionError("incomplete_satellites")
                self.db.execute("UPDATE satellites SET present=0")
                for satellite in data["satellites"]:
                    self.db.execute("""INSERT INTO satellites VALUES(?,?,?,?,1,?)
                        ON CONFLICT(mac) DO UPDATE SET data=excluded.data,last_seen=excluded.last_seen,
                        present=1,observation_id=excluded.observation_id""",
                        (satellite["mac"], json.dumps(satellite, allow_nan=False), at, at, obs))
            if kind == "config" and previous:
                changes = config_diff(previous["data"], data)
                if changes:
                    self.finding("configuration", "Selected configuration changed", json.dumps(changes), obs, at, previous["id"])
            if kind == "wan" and previous and previous["data"] != data:
                self.finding("availability", "WAN state changed", f"{previous['data']['wan_status']} → {data['wan_status']}", obs, at, previous["id"])
            if kind == "uptime" and reboot:
                self.finding("availability", "Router uptime decreased", "Possible reboot or uptime reset. Counter baselines restarted.", obs, at, previous["id"])
            if kind == "logs":
                for index, event in enumerate(fresh):
                    identifier = self.db.execute("INSERT INTO events(observation_id,observed_at,event_at,time_quality,kind,message,snapshot_position) VALUES(?,?,?,?,?,?,?)",
                                    (obs, at, event["event_at"], event["time_quality"], event["kind"], event["message"] if self.demo else '', index)).lastrowid
                    encoded = self.encode_event(event, identifier)
                    self.db.execute('UPDATE events SET message=? WHERE id=?', (encoded, identifier))
                relevant = [e for e in fresh if e["kind"] in {"router_security_label", "port_mapping"}]
                if relevant:
                    self.finding("router_event", f"{len(relevant)} relevant router event(s)", "Inspect the source log snapshot. Router DoS labels are observations, not confirmed attacks.", obs, at)
                disconnects = sum(e["kind"] == "disconnect" for e in fresh)
                if disconnects >= 3:
                    self.finding("disconnects", "Repeated disconnect labels in new log entries", f"{disconnects} entries in this newly observed batch; occurrence timing may be unknown.", obs, at)
                if quality in {"no_overlap_possible_gap", "identical_snapshot_ambiguous"}:
                    # Persist uncertainty on every snapshot even when no new event can be identified.
                    pass
            if kind == "counters":
                samples = self.db.execute("SELECT id,data FROM observations WHERE kind='counters' AND at>=? AND at<? ORDER BY at DESC LIMIT 1440", (at - 86400, at)).fetchall()
                valid_samples = [(r["id"], json.loads(r["data"])["rx_rate"]["bps"]) for r in samples
                                 if json.loads(r["data"])["rx_rate"]["bps"] is not None]
                valid = [rate for _, rate in valid_samples]
                rate = data["rx_rate"]["bps"]
                # At least 12h of two-minute valid samples; spike threshold floor avoids idle noise.
                if len(valid) >= 360 and rate is not None and rate > max(10_000_000, statistics.median(valid) * 5):
                    recent = self.db.execute("SELECT 1 FROM findings WHERE kind='usage' AND at>?", (at - 3600,)).fetchone()
                    if not recent:
                        data["baseline"] = {"observation_ids": [identifier for identifier, _ in valid_samples],
                                            "median_rx_bps": statistics.median(valid),
                                            "threshold_bps": max(10_000_000, statistics.median(valid) * 5),
                                            "valid_samples": len(valid)}
                        self.db.execute("UPDATE observations SET data=? WHERE id=?", (json.dumps(data, sort_keys=True), obs))
                        self.finding("usage", "Aggregate receive rate above recent baseline", "Above 5× the rolling median and 10 Mbps after 360 valid samples. Inspect counter observations; not a threat classification.", obs, at, previous["id"] if previous else None)
            return obs

    def run_start(self, group, at):
        with self.db:
            return self.db.execute("INSERT INTO collection_runs(started_at,group_name,status) VALUES(?,?,'running')", (at, group)).lastrowid

    def run_finish(self, run, group, started, obs=None, error=None):
        now = time.time()
        with self.db:
            self.db.execute("UPDATE collection_runs SET finished_at=?,status=?,error=?,observation_id=?,duration_ms=? WHERE id=?",
                            (now, "failed" if error else "ok", error, obs, (now-started)*1000, run))
            if error:
                state = "unsupported" if error == "unsupported" else "prerequisite" if error == "traffic_meter_disabled" else "error"
                self.capability(group, state, error, now)

    def record_reachability(self, reachable, at):
        previous = self.latest("reachability")
        data = {"state": "reachable" if reachable else "unreachable_from_collector"}
        if previous and previous["data"] == data:
            return
        with self.db:
            obs = self.add_observation("reachability", data, "collector", at)
            if previous:
                self.finding("availability", "Router observation reachability changed", "This is reachability from the collector, not proof of a router outage.", obs, at, previous["id"])

    def recover(self):
        # Called only while holding the collector lock.
        with self.db:
            self.db.execute("UPDATE collection_runs SET status='interrupted',error='collector_interrupted',finished_at=? WHERE status='running'", (time.time(),))

    def prune(self, days, now=None):
        cutoff = (now or time.time()) - days * 86400
        with self.db:
            # Keep latest status for continuity, but never retain expired private logs.
            self.db.execute("DELETE FROM observations WHERE at<? AND (kind='logs' OR id NOT IN (SELECT MAX(id) FROM observations GROUP BY kind))", (cutoff,))
            self.db.execute("DELETE FROM collection_runs WHERE started_at<?", (cutoff,))
            if self.demo or self.log_cipher._key is not None:
                checkpoint = self.read_log_checkpoint()
                if checkpoint:
                    leases = {mac: value for mac, value in checkpoint['leases'].items() if value['seen_at'] >= cutoff}
                    if leases != checkpoint['leases']:
                        self.write_log_checkpoint({**checkpoint, 'leases': leases})


@contextmanager
def collector_lock(path):
    # One collector per repository installation, even across demo/live DBs.
    file = Path(path)
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with file.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CollectionError("collector_already_running") from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
