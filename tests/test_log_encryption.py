import json
import time

import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.collector import Collector
from orbi.config import Settings
from orbi.log_crypto import LogCipher
from orbi.parsing import CollectionError, parse_logs
from orbi.store import Store

KEY = b'k' * 32  # Synthetic test key, never a provisioned key.
MESSAGE = '[Admin login] private-fixture-host.example from 172.16.8.91'


def cipher():
    return LogCipher(lambda: KEY)


def test_messages_absent_from_database_wal_and_findings_and_survive_reopen(tmp_path):
    path = tmp_path / 'logs.db'
    s = Store(path, log_cipher=cipher())
    records = parse_logs(MESSAGE, newest_first=False)
    identifier = s.ingest('logs', {'records': records}, 'soap')
    for file in tmp_path.glob('logs.db*'):
        raw = file.read_bytes()
        assert MESSAGE.encode() not in raw
        assert b'private-fixture-host' not in raw
        assert KEY not in raw
    assert 'private-fixture-host' not in json.dumps([dict(r) for r in s.db.execute('SELECT * FROM findings')])
    envelope = json.loads(s.db.execute('SELECT data FROM observations WHERE id=?', (identifier,)).fetchone()[0])
    assert 'encrypted_log' in envelope
    assert s.latest('logs')['data']['records'] == records
    s.close()
    reopened = Store(path, log_cipher=cipher())
    assert reopened.latest('logs')['data']['records'] == records
    reopened.close()


def test_nonce_randomness_tampering_and_wrong_context():
    c = cipher()
    a, b = c.encrypt({'private': 'fixture'}, 'context'), c.encrypt({'private': 'fixture'}, 'context')
    assert a != b
    for value, context, reader in [(a, 'other-row', c), (a[:-4]+'AAAA', 'context', c), (a, 'context', LogCipher(lambda: b'x'*32))]:
        with pytest.raises(CollectionError, match='log_decryption_failed'):
            reader.decrypt(value, context)


def test_key_unavailable_fails_before_router_read_and_storage(tmp_path):
    def unavailable():
        raise CollectionError('log_key_unavailable')
    s = Store(tmp_path / 'logs.db', log_cipher=LogCipher(unavailable))
    class NoRouter:
        def __init__(self, settings): pass
        def login(self): pytest.fail('Must not contact router when logs cannot be encrypted')
    collector = Collector(Settings(enabled=['logs']), s, NoRouter)
    collector.cycle(force=True)
    assert collector.last_failures == {'logs': 'log_key_unavailable'}
    assert s.db.execute('SELECT count(*) FROM observations').fetchone()[0] == 0
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 0
    s.close()


def test_api_decrypts_searches_and_aggregates_without_leaking_key(tmp_path, monkeypatch):
    path = tmp_path / 'logs.db'
    s = Store(path, log_cipher=cipher())
    a = parse_logs(MESSAGE, newest_first=False)[0]
    b = parse_logs('[DoS attack: SYN/ACK Scan] from 198.51.100.1', newest_first=False)[0]
    now = time.time()
    s.ingest('logs', {'records': [a, a]}, 'soap', now-120)
    s.ingest('logs', {'records': [a, a, b]}, 'soap', now-60)
    s.ingest('logs', {'records': [a, a, b]}, 'soap', now)
    s.close()
    monkeypatch.setattr(LogCipher, 'key', lambda self: KEY)
    with TestClient(create_app(Settings(database=str(path)), demo=False)) as client:
        result = client.get('/api/events?q=private-fixture').json()
        assert result['total'] == 2
        assert all(x['message'] == MESSAGE for x in result['items'])
        assert {x['kind']: x['count'] for x in result['summary']} == {'admin_connection': 2, 'router_security_label': 1}
        assert sum(x['count'] for x in result['hourly']) == 3
        assert 'records' not in result['snapshot']['data']
        evidence = client.get('/api/observations/'+str(result['items'][0]['observation_id'])).json()
        assert evidence['data']['records'][0]['message'] == MESSAGE
        assert client.get('/api/events?kind=router_security_label').json()['total'] == 1
        assert client.get('/api/events?offset=2&limit=1').json()['items'][0]['message'] == MESSAGE
        assert client.get('/api/events?q=%25').json()['total'] == 0  # Literal search, not SQL wildcard.
        assert client.get('/api/events?hours=2161').status_code == 422
        monkeypatch.setattr(LogCipher, 'key', lambda self: b'x'*32)
        locked = client.get('/api/events')
        assert locked.status_code == 503 and MESSAGE not in locked.text
        assert client.get('/api/devices').status_code == 200


def test_existing_plaintext_is_rejected_without_rewrite(tmp_path):
    s = Store(tmp_path / 'legacy.db', log_cipher=cipher())
    with s.db:
        s.db.execute("INSERT INTO observations(at,kind,source,data) VALUES(1,'logs','soap',?)", (json.dumps({'records': []}),))
    with pytest.raises(CollectionError, match='plaintext_logs_require_offline_migration'):
        s.prepare_log_encryption()
    assert s.db.execute("SELECT count(*) FROM observations").fetchone()[0] == 1
    s.close()


def test_wrong_key_cannot_append_or_replace_check(tmp_path):
    path = tmp_path / 'logs.db'
    s = Store(path, log_cipher=cipher())
    s.ingest('logs', {'records': parse_logs(MESSAGE)}, 'soap')
    s.close()
    wrong = Store(path, log_cipher=LogCipher(lambda: b'x'*32))
    with pytest.raises(CollectionError, match='log_decryption_failed'):
        wrong.ingest('logs', {'records': []}, 'soap')
    assert wrong.db.execute('SELECT count(*) FROM observations').fetchone()[0] == 1
    wrong.close()


def test_retention_removes_even_last_log_snapshot_and_its_events(tmp_path):
    s = Store(tmp_path / 'logs.db', log_cipher=cipher())
    s.ingest('logs', {'records': parse_logs(MESSAGE)}, 'soap', 1)
    s.prune(1, now=200000)
    assert s.latest('logs') is None
    assert s.db.execute('SELECT count(*) FROM events').fetchone()[0] == 0
    assert s.db.execute("SELECT 1 FROM metadata WHERE key='log_key_check'").fetchone()
    s.close()


def test_search_cap_is_explicit_and_metadata_aggregates_are_complete(tmp_path, monkeypatch):
    path = tmp_path / 'demo.db'
    s = Store(path, demo=True)
    now = time.time()
    record = parse_logs(MESSAGE)[0]
    s.ingest('logs', {'records': [record]*10002}, 'fixture', now)
    s.close()
    with TestClient(create_app(Settings(database=str(path)), demo=True)) as client:
        result = client.get('/api/events?q=private-fixture&limit=1').json()
        assert result['search_truncated'] and result['total'] == 10000
        assert result['summary'][0]['count'] == 10002
        assert len(result['items']) == 1


def test_setup_requires_attended_terminal(monkeypatch):
    from orbi.log_crypto import setup_logs
    monkeypatch.setattr('orbi.log_crypto.sys.stdin.isatty', lambda: False)
    with pytest.raises(CollectionError, match='provision_in_your_local_terminal'):
        setup_logs()
