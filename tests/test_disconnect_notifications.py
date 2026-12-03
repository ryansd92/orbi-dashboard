import json

import pytest

from orbi.config import Settings
from orbi.notifications import Notifier, message, put
from orbi.parsing import CollectionError
from orbi.store import Store
from test_notifications import A, B, TOKEN, observe, outbox, settings_for


def departures(store):
    return [r for r in outbox(store) if r['kind'] == 'disconnected_device']


def test_confirmed_departure_has_poll_bounds_last_identity_and_evidence(store, monkeypatch):
    notifier = Notifier(store, settings_for(store))
    sent = []
    monkeypatch.setattr(notifier.client, 'send', sent.append)
    observe(store, [], 1000)
    start = observe(store, [A], 1120)
    present = observe(store, [A], 1240)
    first_absent = observe(store, [], 1360)
    assert departures(store) == []
    confirmed = observe(store, [], 1480)
    alert = departures(store)[0]
    details = json.loads(alert['details'])
    assert alert['observation_id'] == confirmed and alert['previous_observation_id'] == present
    assert details['first_absent_observation_id'] == first_absent
    assert details['start_observation_id'] == start
    assert (details['duration_min_seconds'], details['duration_max_seconds']) == (120, 360)
    assert details['first_absent_at'] == 1360 and details['confirmed_at'] == 1480
    assert details['device'] == {'name': 'Fixture device', 'ip': '172.16.4.20'}
    with store.db:
        store.db.execute('INSERT INTO device_nicknames VALUES(?,?,?)', (A, 'TV Exercise Room', 1480))
    text = message(store, alert)
    assert 'TV Exercise Room' in text and 'Estimated connected duration: 2m–6m' in text
    assert '2 successful absent polls' in text and 'Last presence #' + str(present) in text
    assert TOKEN not in text and 'not an independent connectivity test' in text
    notifier.flush(1480)  # Arrival alert remains deliverable.
    notifier.flush(1485)
    assert len(sent) == 2 and 'Device disconnected (Orbi report)' in sent[1]


def test_baseline_session_reports_only_observed_lower_bound(store):
    Notifier(store, settings_for(store))
    observe(store, [A], 1000)
    observe(store, [A], 1120)
    observe(store, [], 1240)
    observe(store, [], 1360)
    alert = departures(store)[0]
    assert json.loads(alert['details'])['duration_max_seconds'] is None
    assert 'Observed for at least 2m; connection start unknown.' in message(store, alert)


def test_only_one_baseline_sighting_does_not_claim_zero_duration(store):
    Notifier(store, settings_for(store))
    observe(store, [A], 1000)
    observe(store, [], 1120)
    observe(store, [], 1240)
    assert 'Connected duration unknown: only one sighting' in message(store, departures(store)[0])


def test_one_missed_poll_does_not_send_departure_and_next_session_starts_fresh(store):
    Notifier(store, settings_for(store))
    observe(store, [A], 1000)
    observe(store, [], 1120)
    observe(store, [A], 1240)
    assert not departures(store)
    observe(store, [A], 1360)
    observe(store, [], 1480)
    observe(store, [], 1600)
    details = json.loads(departures(store)[0]['details'])
    assert details['first_seen_at'] == 1240  # Not the all-time first_seen of 1000.
    assert (details['duration_min_seconds'], details['duration_max_seconds']) == (120, 360)


@pytest.mark.parametrize('change', ['gap', 'source', 'adapter', 'firmware', 'reboot'])
def test_unknown_continuity_never_turns_into_a_departure(store, change):
    Notifier(store, settings_for(store))
    if change == 'reboot':
        store.ingest('uptime', {'uptime_seconds': 9999}, 'soap', 990)
    observe(store, [A], 1000)
    observe(store, [], 1120)
    if change == 'firmware':
        store.ingest('info', {'model': 'RBR40', 'firmware': 'new'}, 'soap', 1200)
    if change == 'reboot':
        store.ingest('uptime', {'uptime_seconds': 10}, 'soap', 1200)
    at = 2000 if change == 'gap' else 1240
    kwargs = {'source': 'http' if change == 'source' else 'soap',
              'adapter': 'basic' if change == 'adapter' else 'GetAttachDevice2'}
    observe(store, [], at, **kwargs)
    observe(store, [], at+120, **kwargs)
    assert not departures(store)
    observe(store, [A], at+240, **kwargs)
    observe(store, [], at+360, **kwargs)
    observe(store, [], at+480, **kwargs)
    assert len(departures(store)) == 1
    assert json.loads(departures(store)[0]['details'])['first_seen_at'] == at+240


def test_restart_preserves_session_and_confirmation_but_does_not_repeat_at_threshold_ten(store):
    settings = settings_for(store, telegram_disconnect_after_misses=10)
    Notifier(store, settings)
    observe(store, [A], 1000)
    observe(store, [A], 1120)
    for i in range(5):
        observe(store, [], 1240 + i*120)
    other = Store(store.path)
    try:
        Notifier(other, settings)
        for i in range(5, 15):
            observe(other, [], 1240 + i*120)
        assert len(departures(other)) == 1
        details = json.loads(departures(other)[0]['details'])
        assert details['first_absent_at'] == 1240 and details['first_seen_at'] == 1000
        assert details['absent_samples'] == 10
    finally:
        other.close()


def test_failed_incomplete_reads_do_not_confirm_and_long_outage_resets_session(store):
    Notifier(store, settings_for(store))
    observe(store, [A], 1000)
    observe(store, [], 1120)
    with pytest.raises(CollectionError):
        store.ingest('devices', {'complete': False, 'devices': []}, 'soap', 1240)
    assert not departures(store)
    observe(store, [], 2000)
    observe(store, [], 2120)
    assert not departures(store)


def test_departure_retry_uses_immutable_session_details_after_reconnect(store, monkeypatch):
    notifier = Notifier(store, settings_for(store))
    observe(store, [A], 1000)
    observe(store, [A], 1120)
    observe(store, [], 1240)
    observe(store, [], 1360)
    sent = []
    def fail(text):
        sent.append(text)
        raise CollectionError('telegram_connection_or_response_failed')
    monkeypatch.setattr(notifier.client, 'send', fail)
    notifier.flush(1360)
    original = departures(store)[0]['details']
    observe(store, [A], 1480)
    monkeypatch.setattr(notifier.client, 'send', sent.append)
    notifier.flush(1480)
    assert sent[0] == sent[1]
    assert departures(store)[0]['details'] == original and departures(store)[0]['status'] == 'sent'


def test_upgrade_existing_checkpoint_does_not_invent_prior_sessions(store):
    notifier = Notifier(store, settings_for(store))
    prior = observe(store, [A], 1000)
    with store.db:
        store.db.execute('DELETE FROM notification_sessions')
        put(store, 'telegram_checkpoint', {'destination': notifier.destination, 'observation_id': prior})
    observe(store, [], 1120)
    observe(store, [], 1240)
    assert not departures(store)
    observe(store, [A], 1360)
    observe(store, [], 1480)
    observe(store, [], 1600)
    assert len(departures(store)) == 1


def test_unobserved_collection_intervenes_and_disabled_mode_do_not_replay_departures(store):
    settings = settings_for(store)
    Notifier(store, settings)
    observe(store, [A], 1000)
    store.notification_destination = None
    observe(store, [A], 1120)  # Another explicit collection, without the notifier.
    Notifier(store, settings)
    observe(store, [], 1240)
    observe(store, [], 1360)
    assert not departures(store)
    observe(store, [A], 1480)
    Notifier(store, Settings())
    observe(store, [], 1600)
    Notifier(store, settings)
    observe(store, [], 1720)
    observe(store, [], 1840)
    assert not departures(store)


def test_session_start_evidence_can_expire_without_losing_duration(store):
    Notifier(store, settings_for(store))
    start = observe(store, [A], 1000)
    observe(store, [A], 1120)
    with store.db:
        store.db.execute('DELETE FROM observations WHERE id=?', (start,))
    observe(store, [], 1240)
    observe(store, [], 1360)
    alert = departures(store)[0]
    assert json.loads(alert['details'])['start_observation_id'] is None
    assert 'at least 2m' in message(store, alert)


def test_scheduled_collector_delivers_departure_without_dashboard(store, monkeypatch):
    from orbi.collector import Collector
    from orbi.telegram import TelegramClient
    settings = settings_for(store)
    settings.enabled = ['devices']
    sent, clock, macs = [], [1000], [A]
    monkeypatch.setattr('orbi.collector.time.time', lambda: clock[0])
    monkeypatch.setattr(TelegramClient, 'send', lambda self, text: sent.append(text))
    class Transport:
        def __init__(self, settings): pass
        def login(self): pass
    collector = Collector(settings, store, Transport)
    monkeypatch.setattr(collector, 'read', lambda *args: ({'complete': True, 'devices': [
        {'mac': mac, 'name': 'Fixture TV', 'ip': '172.16.4.20'} for mac in macs]}, 'soap'))
    collector.run(once=True)
    clock[0] = 1120
    collector.run(once=True)
    macs.clear()
    clock[0] = 1240
    collector.run(once=True)
    assert not sent
    clock[0] = 1360
    collector.run(once=True)
    assert len(sent) == 1 and 'Device disconnected (Orbi report)' in sent[0]
    assert 'Observed for at least 2m' in sent[0]
    clock[0] = 1480
    collector.run(once=True)
    assert len(sent) == 1


@pytest.mark.parametrize('value', [0, 11, True, '2', 1.5])
def test_invalid_disconnect_threshold_rejected(value):
    with pytest.raises(ValueError):
        Settings(telegram_disconnect_after_misses=value).validate()
