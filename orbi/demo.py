"""Entirely synthetic LAN. Never connects to a router or mixes with a live DB."""
import math
import time

from .parsing import parse_logs
from .store import Store, collector_lock


def seed_demo(path):
    store = Store(path, demo=True)
    with collector_lock(store.path.parent / "collector.lock"):
        if store.db.execute("SELECT 1 FROM metadata WHERE key='demo_seed_complete'").fetchone():
            store.close()
            return
        if store.latest("info"):
            store.close()
            from .parsing import CollectionError
            raise CollectionError("demo_seed_incomplete_use_new_database")
        now = time.time()
        start = now - 4 * 3600
        store.ingest("info", {"model": "RBR40", "firmware": "V2.7.6.6"}, "fixture", start)
        store.ingest("uptime", {"uptime_seconds": 14 * 86400}, "fixture", start)
        names = [("Studio MacBook", "5 GHz", "172.16.0.24", 866), ("Living room TV", "5 GHz", "172.16.0.31", 433),
                 ("Home server", "Wired", "172.16.0.10", 1000), ("Kitchen speaker", "2.4 GHz", "172.16.0.42", 72),
                 ("Office display", "Wired", "172.16.0.18", 1000), ("Reading light", "2.4 GHz", "172.16.0.61", 54),
                 ("Tablet", "5 GHz", "172.16.0.29", 433), ("Guest phone", "5 GHz", "172.16.0.87", 433)]
        devices = [{"mac": f"02:00:00:00:00:{i+1:02X}", "name": name, "connection": connection, "ip": ip,
                    "link_rate_mbps": rate, "locally_administered_mac": True,
                    "connected_orbi_mac": f"02:00:00:00:01:{i%3:02X}"} for i, (name, connection, ip, rate) in enumerate(names)]
        # Entirely synthetic identification examples, never live device claims.
        devices[0]["router_details"] = {"model": "MacBook Pro", "type": "Computer", "brand": "Apple", "model_user_set": False, "type_user_set": False}
        devices[3]["router_details"] = {"model": "ZonePlayer ZP100", "type": "Smart Speaker", "brand": "Sonos", "model_user_set": False, "type_user_set": False}
        store.ingest("devices", {"devices": devices[:7], "complete": True}, "fixture", start)
        store.ingest("devices", {"devices": devices, "complete": True}, "fixture", now - 1200)
        store.ingest("devices", {"devices": devices[:6] + devices[7:], "complete": True}, "fixture", now - 15)
        satellites = [{"mac": f"02:00:00:00:01:{i+1:02X}", "name": name, "ip": f"172.16.0.{i+2}",
                       "model": "RBW30", "firmware": "V2.6.2.6", "connection": "5GHz",
                       "parent_mac": "02:00:00:00:01:00", "hops": 1, "backhaul_status": "good",
                       "backhaul_status_code": "2", "signal_value": -58-i*10, "signal_unit": None}
                      for i, name in enumerate(["Upstairs landing", "Garden room"])]
        for at, nodes in [(start, satellites), (now-375, satellites), (now-255, satellites[:1]),
                          (now-135, satellites), (now-15, satellites)]:
            store.ingest("satellites", {"satellites": nodes, "complete": True, "adapter": "GetAllSatellites"}, "fixture", at)
        store.ingest("wan", {"wan_status": "connected"}, "fixture", start)
        store.ingest("wan", {"wan_status": "disconnected"}, "fixture", now - 2400)
        store.ingest("wan", {"wan_status": "connected"}, "fixture", now - 15)
        store.ingest("config", {"lan_ip": "172.16.0.1", "lan_subnet": "255.255.255.0", "dhcp_enabled": True}, "fixture", start)
        store.ingest("config", {"lan_ip": "172.16.0.1", "lan_subnet": "255.255.254.0", "dhcp_enabled": True}, "fixture", now - 1800)
        rx, tx = 1_000_000_000, 200_000_000
        for i in range(121):
            rate = 8 + 12 * (math.sin(i / 8) + 1) + (35 if 65 < i < 80 else 0)
            rx += int(rate * 1_000_000 / 8 * 120)
            tx += int((1.5 + 3 * (math.sin(i / 11) + 1)) * 1_000_000 / 8 * 120)
            store.ingest("counters", {"rx": rx, "tx": tx, "epoch": start}, "fixture", start + i * 120)
        logs = parse_logs("\n".join([
            "[Admin login] from source 172.16.0.24, Wednesday, December 02, 2026 08:00:01",
            "[DHCP IP: 172.16.0.23] to MAC address 02:00:00:00:00:01, Wednesday, December 02, 2026 08:10:00",
            "[DHCP IP: 172.16.0.24] to MAC address 02:00:00:00:00:01, Wednesday, December 02, 2026 08:20:00",
            "[Internet disconnected] Wednesday, December 02, 2026 08:30:01",
            "[Internet connected] Wednesday, December 02, 2026 08:30:12",
            "[DoS attack: SYN/ACK Scan] from source 198.51.100.22, Wednesday, December 02, 2026 08:45:01",
            "[Admin login] from source 172.16.0.24, Wednesday, December 02, 2026 08:55:01",
        ]), "America/New_York", newest_first=False)
        store.ingest("logs", {"records": logs}, "fixture", now - 30)
        store.ingest("uptime", {"uptime_seconds": 14 * 86400 + 14400}, "fixture", now - 15)
        store.ingest("info", {"model": "RBR40", "firmware": "V2.7.6.6", "router_mac": "02:00:00:00:01:00"}, "fixture", now - 15)
        store.ingest("traffic", {"totals": {"today_download": 18.42, "today_upload": 2.16, "month_download": 326.7, "month_upload": 41.2},
                                 "unit": "GB (synthetic)", "throughput": None}, "fixture", now - 30)
        store.record_reachability(True, now - 15)
        with store.db:
            obs = store.add_observation("internet", {"state": "reachable", "consecutive_misses": 0,
                "results": [{"target": target, "reply": True, "error": None} for target in ("1.1.1.1", "8.8.8.8")]}, "fixture", now - 15)
            store.capability("internet", "simulated", "Synthetic IPv4 reachability; no external checks made.", now, obs)
            for model, published in [('RBR40', 'V2.7.6.6'), ('RBW30', 'V2.6.2.6')]:
                import json
                catalog = {'model': model, 'latest_version': published, 'support_status': 'end_of_service',
                           'source_url': f'https://www.netgear.com/support/product/{model.lower()}',
                           'release_notes_url': None, 'adapter': 'synthetic-catalog-fixture'}
                obs = store.add_observation('firmware_catalog_' + model, catalog, 'fixture', now)
                store.db.execute('''INSERT INTO firmware_catalog(model,data,checked_at,attempted_at,next_attempt_at,observation_id)
                    VALUES(?,?,?,?,?,?)''', (model, json.dumps(catalog), now, now, now+86400, obs))
            store.capability("throughput", "simulated", "Synthetic cumulative WAN byte counters; no live counter source validated.", now)
            for kind in ["info", "devices", "satellites", "wan", "uptime", "logs", "traffic", "config"]:
                obs = store.latest(kind)
                store.db.execute("INSERT INTO collection_runs(started_at,finished_at,group_name,status,observation_id,duration_ms) VALUES(?,?,?,'ok',?,?)",
                                 (obs["at"] - .2, obs["at"], kind, obs["id"], 200))
            store.db.execute("INSERT INTO metadata VALUES ('demo_seed_complete','1')")
    store.close()
