import json
import time
import pytest

from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.config import Settings
from orbi.event_labels import explain_event
from orbi.log_cleanup import cleanup_dhcp
from orbi.log_crypto import LogCipher
from orbi.parsing import parse_logs, log_overlap
from orbi.parsing import CollectionError
from orbi.store import Store

MAC = '02:00:00:00:00:01'
KEY = b'k' * 32


def lease(ip, minute=0):
    return parse_logs(f'[DHCP IP: {ip}] to MAC address {MAC.lower()}, Wednesday, December 02, 2026 15:{minute:02d}:00')[0]


def open_store(path):
    return Store(path, log_cipher=LogCipher(lambda: KEY))


def test_only_changes_are_retained_and_survive_reopen(tmp_path):
    path = tmp_path / 'logs.db'
    s = open_store(path)
    first, repeat, changed = lease('172.16.8.20'), lease('172.16.8.20', 1), lease('172.16.8.21', 2)
    s.ingest('logs', {'records': [first, repeat]}, 'soap', 1000)
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 0
    assert s.latest('logs')['data']['records'] == []
    assert s.latest('logs')['data']['suppressed'] == {'dhcp_baselines': 1, 'dhcp_renewals': 1}
    checkpoint_raw = s.db.execute("SELECT value FROM metadata WHERE key='log_checkpoint'").fetchone()[0]
    assert MAC not in checkpoint_raw and '172.16.8.20' not in checkpoint_raw
    s.close()
    s = open_store(path)
    s.ingest('logs', {'records': [repeat, changed]}, 'soap', 1060)
    row = s.decode(s.db.execute('SELECT * FROM events').fetchone())
    assert row['kind'] == 'dhcp_ip_changed'
    assert row['change']['previous_ip'] == '172.16.8.20'
    assert row['change']['ip'] == '172.16.8.21'
    s.ingest('logs', {'records': [repeat, changed]}, 'soap', 1120)
    assert s.latest('logs')['data']['records'] == []
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 1
    s.close()


def legacy_snapshot(s, records, at, add_events=True):
    s.prepare_log_encryption()
    with s.db:
        obs = s.add_observation('logs', {'records': records, 'epoch': None}, 'soap', at)
        if add_events:
            for index, record in enumerate(records):
                identifier = s.db.execute("INSERT INTO events(observation_id,observed_at,event_at,time_quality,kind,message,snapshot_position) VALUES(?,?,NULL,'timezone_unknown','router','',?)", (obs, at, index)).lastrowid
                s.db.execute('UPDATE events SET message=? WHERE id=?', (s.log_cipher.encrypt(record['message'], s.log_context('event', identifier)), identifier))
    return obs


def test_cleanup_preserves_changes_evidence_other_events_and_replay_checkpoint(tmp_path):
    s = open_store(tmp_path / 'logs.db')
    admin = parse_logs('[Admin login] synthetic control')[0]
    records = [lease('172.16.8.20'), lease('172.16.8.20', 1), lease('172.16.8.21', 2), admin]
    evidence = legacy_snapshot(s, records, 1000)
    legacy_snapshot(s, records, 1060, False)
    result = cleanup_dhcp(s)
    assert result == {'removed': 2, 'ip_changes': 1, 'snapshots_rewritten': 2}
    rows = [s.decode(r) for r in s.db.execute('SELECT * FROM events ORDER BY id')]
    assert [r['kind'] for r in rows] == ['dhcp_ip_changed', 'admin_connection']
    assert all(r['observation_id'] == evidence for r in rows)
    for row in s.db.execute("SELECT * FROM observations WHERE kind='logs'"):
        assert all(r['message'] != records[0]['message'] for r in s.decode(row)['data']['records'])
    assert s.latest('logs')['data']['records'] == []
    s.ingest('logs', {'records': records}, 'soap', 1120)
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 2
    assert cleanup_dhcp(s)['removed'] == 0
    s.close()


def test_classification_changes_do_not_duplicate_snapshot():
    row = lease('172.16.8.20')
    assert log_overlap([{**row, 'kind': 'router'}], [row])[0] == []
    assert explain_event('[DHCP IP: invalid] to MAC address 02:00:00:00:00:01')['kind'] == 'router'


def test_device_links_use_explicit_mac_and_nickname_search(tmp_path, monkeypatch):
    path = tmp_path / 'logs.db'
    s = open_store(path)
    s.ingest('devices', {'complete': True, 'devices': [{'mac': MAC, 'name': 'TEST-LAPTOP', 'ip': '172.16.8.21'}]}, 'fixture')
    with s.db:
        s.db.execute('INSERT INTO device_nicknames VALUES(?,?,?)', (MAC, 'Office laptop', time.time()))
    s.ingest('logs', {'records': [lease('172.16.8.20'), lease('172.16.8.21', 1), parse_logs('[Admin login] from source 172.16.8.21')[0]]}, 'soap')
    s.close()
    monkeypatch.setattr(LogCipher, 'key', lambda self: KEY)
    with TestClient(create_app(Settings(database=str(path)), demo=False)) as client:
        events = client.get('/api/events', params={'device_mac': MAC.lower()}).json()
        assert events['total'] == 1
        assert events['items'][0]['device']['nickname'] == 'Office laptop'
        assert events['items'][0]['interpretation']['title'] == 'IP address changed'
        assert client.get('/api/events?q=Office%20laptop').json()['total'] == 1
        admin = client.get('/api/events?kind=admin_connection').json()['items'][0]
        assert admin['device'] is None  # Current IP ownership is not historical proof.
        assert client.get('/api/events?device_mac=bad').status_code == 422


def test_epoch_change_resets_baseline_without_false_change(tmp_path):
    s = open_store(tmp_path / 'logs.db')
    s.ingest('uptime', {'uptime_seconds': 100}, 'fixture', 1000)
    s.ingest('logs', {'records': [lease('172.16.8.20')]}, 'soap', 1000)
    s.ingest('uptime', {'uptime_seconds': 1}, 'fixture', 1100)
    s.ingest('logs', {'records': [lease('172.16.8.21')]}, 'soap', 1100)
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 0
    s.close()


def test_cleanup_does_not_compare_leases_across_known_reboots(tmp_path):
    s = open_store(tmp_path / 'logs.db')
    legacy_snapshot(s, [lease('172.16.8.20')], 1000)
    identifier = legacy_snapshot(s, [lease('172.16.8.21', 1)], 1100)
    with s.db:
        data = {'records': [lease('172.16.8.21', 1)], 'epoch': 1099}
        encrypted = s.log_cipher.encrypt(data, s.log_context('observation', identifier))
        s.db.execute('UPDATE observations SET data=? WHERE id=?', (json.dumps({'encrypted_log': encrypted}), identifier))
    result = cleanup_dhcp(s)
    assert result['removed'] == 2
    assert result['ip_changes'] == 0
    assert s.read_log_checkpoint()['leases'][MAC]['ip'] == '172.16.8.21'
    s.close()


def test_failed_ingest_rolls_back_address_baseline_and_overlap_checkpoint(tmp_path, monkeypatch):
    s = open_store(tmp_path / 'logs.db')
    first, changed = lease('172.16.8.20'), lease('172.16.8.21', 1)
    s.ingest('logs', {'records': [first]}, 'soap', 1000)
    checkpoint = s.read_log_checkpoint()
    original = s.add_observation

    def fail(*args, **kwargs):
        raise RuntimeError('simulated write interruption')

    monkeypatch.setattr(s, 'add_observation', fail)
    with pytest.raises(RuntimeError):
        s.ingest('logs', {'records': [first, changed]}, 'soap', 1060)
    assert s.read_log_checkpoint() == checkpoint
    monkeypatch.setattr(s, 'add_observation', original)
    s.ingest('logs', {'records': [first, changed]}, 'soap', 1120)
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 1
    assert s.decode(s.db.execute('SELECT * FROM events').fetchone())['change']['previous_ip'] == '172.16.8.20'
    s.close()


def test_cleanup_decryption_failure_rolls_back_prior_deletions(tmp_path):
    s = open_store(tmp_path / 'logs.db')
    legacy_snapshot(s, [lease('172.16.8.20'), lease('172.16.8.21', 1)], 1000)
    with s.db:
        s.db.execute("UPDATE events SET message='orbi-log:v1:corrupt' WHERE id=2")
    with pytest.raises(CollectionError):
        cleanup_dhcp(s)
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 2
    assert s.read_log_checkpoint() is None
    assert len(s.latest('logs')['data']['records']) == 2
    s.close()
