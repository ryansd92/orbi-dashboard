import json
import ssl

import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.config import Settings
from orbi.notifications import Notifier, meta
from orbi.parsing import CollectionError
from orbi.store import Store
from orbi.telegram import TelegramClient, load_credentials, paired_chat

TOKEN = '123456789:' + 'x' * 35
A, B = '02:00:00:00:01:01', '02:00:00:00:01:02'


def settings_for(store, **options):
    settings = Settings(database=str(store.path), telegram_enabled=True, **options)
    file = store.path.parent / 'telegram.json'
    file.write_text(json.dumps({'bot_token': TOKEN, 'chat_id': '123456'}))
    file.chmod(0o600)
    return settings


def observe(store, macs, at, source='soap', adapter='GetAttachDevice2'):
    return store.ingest('devices', {'complete': True, 'adapter': adapter, 'devices': [
        {'mac': mac, 'name': 'Fixture device', 'ip': '172.16.4.20'} for mac in macs]}, source, at)


def outbox(store):
    return [dict(r) for r in store.db.execute('SELECT * FROM notification_outbox ORDER BY id')]


def test_new_return_no_flood_or_repeated_poll_alert_and_nickname(store, monkeypatch):
    settings = settings_for(store)
    notifier = Notifier(store, settings)
    sent = []
    monkeypatch.setattr(notifier.client, 'send', sent.append)
    observe(store, [A], 1000)  # Quiet first baseline.
    assert outbox(store) == []
    observe(store, [A, B], 1120)
    observe(store, [A, B], 1240)
    observe(store, [A], 1360)
    returning = observe(store, [A, B], 1480)
    assert [r['kind'] for r in outbox(store)] == ['new_device', 'returned_device']
    assert outbox(store)[1]['previous_observation_id'] == returning - 1
    with store.db:
        store.db.execute('INSERT INTO device_nicknames VALUES(?,?,?)', (B, 'Office lamp', 1400))
    notifier.flush(1480)
    assert 'Office lamp' in sent[0] and B in sent[0] and TOKEN not in sent[0]
    notifier.flush(1481)  # Global delivery pacing.
    assert len(sent) == 1
    notifier.flush(1485)
    assert len(sent) == 2
    assert all(row['status'] == 'sent' for row in outbox(store))
    notifier.flush(1490)
    assert len(sent) == 2


def test_restart_preserves_queue_and_missing_baseline(store):
    settings = settings_for(store)
    Notifier(store, settings)
    observe(store, [A], 1000)
    observe(store, [], 1120)
    other = Store(store.path)
    try:
        Notifier(other, settings)
        observe(other, [A], 1240)
        assert [r['kind'] for r in outbox(other)] == ['returned_device']
    finally:
        other.close()


@pytest.mark.parametrize('change', ['gap', 'adapter', 'source', 'firmware'])
def test_unknown_gaps_and_collection_changes_do_not_create_returns(store, change):
    Notifier(store, settings_for(store))
    observe(store, [A], 1000)
    observe(store, [], 1120)
    if change == 'firmware':
        store.ingest('info', {'firmware': 'new', 'model': 'fixture'}, 'soap', 1200)
    observe(store, [A], 2000 if change == 'gap' else 1240,
            source='http' if change == 'source' else 'soap',
            adapter='basic' if change == 'adapter' else 'GetAttachDevice2')
    assert outbox(store) == []


def test_incomplete_snapshot_and_rollback_do_not_advance_notification_state(store, monkeypatch):
    Notifier(store, settings_for(store))
    observe(store, [A], 1000)
    with pytest.raises(CollectionError):
        store.ingest('devices', {'complete': False, 'devices': []}, 'soap', 1120)
    assert outbox(store) == []
    original = store.finding
    def fail(*args, **kwargs):
        raise RuntimeError('simulated write failure')
    monkeypatch.setattr(store, 'finding', fail)
    with pytest.raises(RuntimeError):
        observe(store, [A, B], 1240)
    assert outbox(store) == []
    monkeypatch.setattr(store, 'finding', original)
    observe(store, [A, B], 1240)
    assert len(outbox(store)) == 1


def test_consecutive_absence_threshold(store):
    Notifier(store, settings_for(store, telegram_return_after_misses=2))
    observe(store, [A], 1000)
    observe(store, [], 1120)
    observe(store, [A], 1240)
    assert outbox(store) == []
    observe(store, [], 1360)
    observe(store, [], 1480)
    observe(store, [A], 1600)
    assert [r['kind'] for r in outbox(store)] == ['disconnected_device', 'returned_device']


def test_retry_after_backoff_recovery_expiry_and_changed_destination(store, monkeypatch):
    settings = settings_for(store)
    notifier = Notifier(store, settings)
    observe(store, [A], 1000)
    observe(store, [A, B], 1120)
    calls = []
    def limited(text):
        calls.append(text)
        error = CollectionError('telegram_rate_limited')
        error.retry_after = 180
        raise error
    monkeypatch.setattr(notifier.client, 'send', limited)
    notifier.flush(1120)
    notifier.flush(1200)
    assert len(calls) == 1 and outbox(store)[0]['status'] == 'pending'
    monkeypatch.setattr(notifier.client, 'send', calls.append)
    notifier.flush(1300)
    assert outbox(store)[0]['status'] == 'sent'
    observe(store, [A], 1360)
    observe(store, [A, B], 1480)
    notifier.flush(1480+86401)
    assert outbox(store)[1]['status'] == 'expired'
    observe(store, [A], 1600)
    observe(store, [A, B], 1720)
    file = store.path.parent / 'telegram.json'
    file.write_text(json.dumps({'bot_token': TOKEN, 'chat_id': '777777'}))
    replacement = Notifier(store, settings)
    monkeypatch.setattr(replacement.client, 'send', lambda *_: pytest.fail('Old alerts must not reach a new destination'))
    replacement.flush(1800)
    assert outbox(store)[2]['status'] == 'cancelled'


def test_disabled_and_demo_never_load_token_or_send(store, tmp_path, monkeypatch):
    monkeypatch.setattr('orbi.telegram.load_credentials', lambda *_: pytest.fail('Disabled/demo must not load secrets'))
    Notifier(store, Settings()).flush()
    observe(store, [A], 1000)
    assert outbox(store) == []
    demo = Store(tmp_path / 'demo.sqlite3', demo=True)
    try:
        Notifier(demo, Settings(telegram_enabled=True)).flush()
        observe(demo, [A], 1000)
        observe(demo, [A, B], 1120)
        assert outbox(demo) == []
    finally:
        demo.close()


def test_local_permissions_pairing_and_safe_api_health(store, monkeypatch):
    settings = settings_for(store)
    assert load_credentials(settings) == (TOKEN, '123456')
    path = store.path.parent / 'telegram.json'
    path.chmod(0o644)
    with pytest.raises(CollectionError, match='telegram_credentials_permissions'):
        load_credentials(settings)
    notifier = Notifier(store, settings)
    assert notifier.client is None
    assert meta(store, 'telegram_health')['error'] == 'telegram_credentials_permissions'
    with TestClient(create_app(settings, demo=False)) as client:
        response = client.get('/api/health')
        assert response.status_code == 200
        assert TOKEN not in response.text and '123456' not in response.text
        assert response.json()['telegram']['delivery']['error'] == 'telegram_credentials_permissions'
    valid = {'message': {'text': '/start challenge', 'chat': {'id': 123456, 'type': 'private'}, 'from': {'id': 123456, 'is_bot': False}}}
    assert paired_chat([valid], 'challenge') == '123456'
    for updates in [[], [{'message': {**valid['message'], 'text': '/start wrong'}}],
                    [{'message': {**valid['message'], 'chat': {'id': 123456, 'type': 'group'}}}]]:
        with pytest.raises(CollectionError):
            paired_chat(updates, 'challenge')


def test_telegram_uses_validated_tls_fixed_host_bounded_body_and_no_redirect(monkeypatch):
    seen = []
    class Reply:
        status = 200
        body = {'ok': True, 'result': {'message_id': 1}}
        done = False
        def read1(self, limit):
            assert 1 <= limit <= 65536
            if self.done:
                return b''
            self.done = True
            return json.dumps(self.body).encode()
    class Connection:
        sock = None
        def __init__(self, host, timeout, context):
            assert host == 'api.telegram.org' and timeout == 8
            assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        def request(self, method, path, body, headers):
            seen.append(json.loads(body))
            assert method == 'POST' and path == f'/bot{TOKEN}/sendMessage'
        def getresponse(self): return Reply()
        def close(self): pass
    monkeypatch.setattr('orbi.telegram.http.client.HTTPSConnection', Connection)
    client = TelegramClient(TOKEN, '123456')
    client.send('fixture only')
    assert seen[0]['text'] == 'fixture only' and 'parse_mode' not in seen[0]
    Reply.status = 302
    with pytest.raises(CollectionError, match='telegram_response_refused'):
        client.send('fixture only')
    Reply.status, Reply.body = 429, {'ok': False, 'error_code': 429, 'description': TOKEN, 'parameters': {'retry_after': 30}}
    with pytest.raises(CollectionError) as caught:
        client.send('fixture only')
    assert caught.value.retry_after == 30 and TOKEN not in str(caught.value)


def test_setup_pairs_locally_preserves_router_settings_and_never_prints_token(tmp_path, monkeypatch, capsys):
    from orbi.config import load_settings
    from orbi.telegram import setup
    config = tmp_path / 'config.toml'
    config.write_text('database=' + json.dumps(str(tmp_path / 'live.sqlite3')) + '\nrouter_host="172.16.4.1"\npassword="local-router-secret"\n')
    config.chmod(0o600)
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('orbi.telegram.getpass.getpass', lambda _: TOKEN)
    monkeypatch.setattr('orbi.telegram.secrets.token_hex', lambda _: 'challenge')
    monkeypatch.setattr('builtins.input', lambda _: '')
    stored = []
    monkeypatch.setattr('orbi.telegram_keychain.helper', lambda provision=False: tmp_path / 'fake-helper')
    monkeypatch.setattr('orbi.telegram_keychain.store_token', lambda token, replace=False: stored.append((token, replace)))
    monkeypatch.setattr('orbi.telegram_keychain.read_token', lambda: TOKEN)
    calls = []
    def request(self, method, payload):
        calls.append(method)
        if method == 'getMe':
            return {'is_bot': True, 'username': 'FixtureOrbiBot'}
        return [{'message': {'text': '/start challenge', 'chat': {'type': 'private', 'id': 123456}, 'from': {'id': 123456, 'is_bot': False}}}]
    monkeypatch.setattr(TelegramClient, 'request', request)
    setup(str(config))
    result = load_settings(str(config))
    assert result.telegram_enabled and result.password == 'local-router-secret' and result.router_host == '172.16.4.1'
    assert calls == ['getMe', 'getUpdates']
    assert load_credentials(result) == (TOKEN, '123456')
    assert stored == [(TOKEN, False)]
    assert json.loads((tmp_path / 'telegram.json').read_text()) == {'token_source': 'keychain', 'chat_id': '123456'}
    assert (tmp_path / 'telegram.json').stat().st_mode & 0o777 == 0o600
    assert TOKEN not in capsys.readouterr().out


def test_scheduled_collector_enqueues_and_delivers_without_dashboard(store, monkeypatch):
    from orbi.collector import Collector
    settings = settings_for(store)
    settings.enabled = ['devices']
    sent = []
    monkeypatch.setattr(TelegramClient, 'send', lambda self, text: sent.append(text))
    class Transport:
        def __init__(self, _): pass
        def login(self): pass
    macs = [A]
    collector = Collector(settings, store, Transport)
    monkeypatch.setattr(collector, 'read', lambda *args: ({'complete': True, 'devices': [
        {'mac': mac, 'name': 'Fixture device', 'ip': '172.16.4.20'} for mac in macs]}, 'soap'))
    collector.run(once=True)
    assert sent == []
    macs.append(B)
    collector.run(once=True)
    assert len(sent) == 1 and B in sent[0]
