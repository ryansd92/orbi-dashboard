import json
import time
import pytest
from orbi.parsing import CollectionError, parse_logs
from orbi.store import Store, collector_lock

DEVICE = {'mac': '02:00:00:00:00:01', 'name': 'Fixture laptop', 'ip': '172.16.4.22', 'connection': 'Wireless', 'link_rate_mbps': 866}

def test_device_first_last_history_and_evidence(store):
    first = store.ingest('devices', {'devices': [DEVICE], 'complete': True}, 'fixture', 100)
    store.ingest('devices', {'devices': [DEVICE], 'complete': True}, 'fixture', 200)
    store.ingest('devices', {'devices': [], 'complete': True}, 'fixture', 300)
    row = dict(store.db.execute('SELECT * FROM devices').fetchone())
    assert (row['first_seen'], row['last_seen'], row['present']) == (100, 200, 0)
    findings = store.db.execute('SELECT * FROM findings').fetchall()
    assert len(findings) == 1 and findings[0]['observation_id'] == first

def test_failed_device_snapshot_transaction_does_not_remove_known_devices(store):
    store.ingest('devices', {'devices': [DEVICE], 'complete': True}, 'fixture', 100)
    with pytest.raises(CollectionError):
        store.ingest('devices', {'devices': [], 'complete': False}, 'fixture', 200)
    assert store.db.execute('SELECT present FROM devices').fetchone()[0] == 1
    assert store.db.execute("SELECT COUNT(*) FROM observations WHERE kind='devices'").fetchone()[0] == 1

def test_config_diff_links_both_snapshots_and_missing_is_unknown(store):
    a = store.ingest('config', {'dhcp_enabled': True, 'lan_ip': '172.16.4.1'}, 'fixture', 100)
    b = store.ingest('config', {'dhcp_enabled': False}, 'fixture', 200)
    change = store.db.execute('SELECT * FROM findings').fetchone()
    assert change['observation_id'] == b and change['previous_observation_id'] == a
    assert json.loads(change['detail']) == [{'field': 'dhcp_enabled', 'before': True, 'after': False}]

def test_log_snapshot_multiplicity_overlap_and_epoch_reset(store):
    a = parse_logs('[Admin login] fixture A', newest_first=False)[0]
    b = parse_logs('[Admin login] fixture B', newest_first=False)[0]
    store.ingest('logs', {'records': [a, a]}, 'fixture', 100)
    store.ingest('logs', {'records': [a, a, b]}, 'fixture', 200)
    store.ingest('logs', {'records': [a, a, b]}, 'fixture', 300)
    assert store.db.execute('SELECT COUNT(*) FROM events').fetchone()[0] == 3
    assert store.latest('logs')['data']['deduplication'] == 'identical_snapshot_ambiguous'
    store.ingest('uptime', {'uptime_seconds': 1000}, 'fixture', 400)
    store.ingest('uptime', {'uptime_seconds': 5}, 'fixture', 500)
    store.ingest('logs', {'records': [a]}, 'fixture', 510)
    assert store.db.execute('SELECT COUNT(*) FROM events').fetchone()[0] == 4

def test_reboot_and_firmware_change_invalidate_trust(store):
    store.ingest('info', {'model': 'RBR40', 'firmware': 'v1'}, 'fixture', 100)
    store.ingest('uptime', {'uptime_seconds': 2000}, 'fixture', 100)
    store.ingest('uptime', {'uptime_seconds': 2001}, 'fixture', 101)
    assert store.latest('uptime')['data']['epoch'] == 100
    store.ingest('uptime', {'uptime_seconds': 2}, 'fixture', 102)
    assert store.latest('uptime')['data']['epoch'] == 102
    with store.db:
        store.db.execute("UPDATE capabilities SET state='verified',verified_firmware='v1'")
    store.ingest('info', {'model': 'RBR40', 'firmware': 'v2'}, 'fixture', 105)
    assert store.db.execute("SELECT COUNT(*) FROM capabilities WHERE state='verified'").fetchone()[0] == 0

def test_retention_cascades_evidence_and_preserves_latest_and_inventory(store):
    store.ingest('devices', {'devices': [DEVICE], 'complete': True}, 'fixture', 1)
    store.ingest('devices', {'devices': [DEVICE], 'complete': True}, 'fixture', 200000)
    store.prune(1, now=200000)
    assert store.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0] == 1
    assert store.db.execute('SELECT COUNT(*) FROM findings').fetchone()[0] == 0
    assert store.db.execute('SELECT first_seen FROM devices').fetchone()[0] == 1

def test_demo_and_live_cannot_share_database(tmp_path):
    path = tmp_path / 'db.sqlite3'
    Store(path, demo=True).close()
    with pytest.raises(CollectionError, match='database_mode_mismatch'):
        Store(path)

def test_exclusive_lock_and_release(tmp_path):
    path = tmp_path / 'collector.lock'
    with collector_lock(path):
        with pytest.raises(CollectionError, match='collector_already_running'):
            with collector_lock(path):
                pass
    with collector_lock(path):
        pass

def test_recovery_marks_interrupted_runs(store):
    store.run_start('devices', time.time())
    store.recover()
    assert store.db.execute('SELECT status FROM collection_runs').fetchone()[0] == 'interrupted'

def test_usage_baseline_requires_enough_valid_samples_and_links_evidence(tmp_path):
    demo = Store(tmp_path / 'usage.sqlite3', demo=True)
    try:
        total = 0
        for i in range(361):
            total += 1000 * 120
            demo.ingest('counters', {'rx': total, 'tx': total, 'epoch': 1}, 'fixture', 1000 + i * 120)
        assert demo.db.execute("SELECT COUNT(*) FROM findings WHERE kind='usage'").fetchone()[0] == 0
        total += 20_000_000 / 8 * 120
        obs = demo.ingest('counters', {'rx': total, 'tx': total, 'epoch': 1}, 'fixture', 1000 + 361 * 120)
        finding = demo.db.execute("SELECT * FROM findings WHERE kind='usage'").fetchone()
        assert finding['observation_id'] == obs
        assert finding['previous_observation_id'] is not None
        demo.ingest('counters', {'rx': 10, 'tx': 10, 'epoch': 2}, 'fixture', 1000 + 362 * 120)
        assert demo.latest('counters')['data']['rx_rate']['bps'] is None
    finally:
        demo.close()

def test_live_counter_ingestion_requires_validated_adapter(store):
    with pytest.raises(CollectionError, match='counter_source_not_validated'):
        store.ingest('counters', {'rx': 1000, 'tx': 1000, 'epoch': 1}, 'soap', 100)

def test_nickname_migration_preserves_existing_inventory(tmp_path):
    import sqlite3
    from pathlib import Path
    from orbi import store as store_module
    path = tmp_path / 'existing.sqlite3'
    with sqlite3.connect(path) as db:
        db.executescript((Path(store_module.__file__).parent / 'migrations/001_initial.sql').read_text())
        db.execute('CREATE TABLE schema_migrations(version TEXT PRIMARY KEY)')
        db.execute("INSERT INTO schema_migrations VALUES('001_initial.sql')")
        db.execute("INSERT INTO metadata VALUES('mode','live')")
        db.execute("INSERT INTO devices(mac,name,first_seen,last_seen,present) VALUES('02:00:00:00:00:01','Original',1,2,1)")
    for _ in range(2):
        db = Store(path)
        assert db.db.execute('SELECT name,first_seen FROM devices').fetchone()[:] == ('Original', 1)
        assert db.db.execute('SELECT COUNT(*) FROM device_nicknames').fetchone()[0] == 0
        assert db.db.execute("SELECT COUNT(*) FROM schema_migrations WHERE version='002_device_nicknames.sql'").fetchone()[0] == 1
        db.close()
