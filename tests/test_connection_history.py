from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.config import Settings
from orbi.history import connection_history
from orbi.store import Store

MAC = '02:00:00:00:00:01'


def snapshot(store, at, listed=True, adapter='basic', source='fixture'):
    return store.ingest('devices', {'devices': [{'mac': MAC, 'name': 'Test TV'}] if listed else [],
                                   'complete': True, 'adapter': adapter}, source, at)


def test_arrival_departure_evidence_and_window_boundary(tmp_path):
    s = Store(tmp_path / 'test.db')
    a = snapshot(s, 1000)
    b = snapshot(s, 1120, False)
    c = snapshot(s, 1240)
    snapshot(s, 1360)
    h = connection_history(s.db, MAC, 1000, 1050, 1400, 120)
    assert (h['arrivals'], h['departures']) == (1, 1)
    assert [x['state'] for x in h['segments']] == ['listed', 'not_listed', 'listed']
    assert h['segments'][0]['start'] == 1050
    assert h['changes'][0]['observation_id'] == c
    assert h['changes'][0]['previous_observation_id'] == b
    assert h['changes'][1]['previous_observation_id'] == a
    assert h['sample_count'] == 3
    s.close()


def test_missing_collection_and_stale_tail_are_unknown_not_departures(tmp_path):
    s = Store(tmp_path / 'test.db')
    snapshot(s, 1000)
    snapshot(s, 2000, False)
    h = connection_history(s.db, MAC, 1000, 900, 2500, 120)
    assert (h['arrivals'], h['departures']) == (0, 0)
    assert [c['kind'] for c in h['changes']] == ['resumed', 'first_seen']
    assert [(x['state'], x['start'], x['end']) for x in h['segments']] == [
        ('unknown', 900, 1000), ('listed', 1000, 1300), ('unknown', 1300, 2000),
        ('not_listed', 2000, 2300), ('unknown', 2300, 2500)]
    s.close()


def test_source_change_and_retention_do_not_invent_arrivals(tmp_path):
    s = Store(tmp_path / 'test.db')
    snapshot(s, 1000, False)
    snapshot(s, 1120, adapter='extended')
    h = connection_history(s.db, MAC, 500, 900, 1200, 120)
    assert h['arrivals'] == 0
    assert [c['kind'] for c in h['changes']] == ['resumed', 'baseline']
    with s.db:
        s.db.execute('DELETE FROM observations')
    empty = connection_history(s.db, MAC, 500, 900, 1200, 120)
    assert empty['changes'] == [] and empty['segments'][0]['state'] == 'unknown'
    s.close()


def test_equal_timestamps_and_history_before_first_seen(tmp_path):
    s = Store(tmp_path / 'test.db')
    snapshot(s, 900, False)
    snapshot(s, 1000)
    snapshot(s, 1000, False)
    h = connection_history(s.db, MAC, 1000, 800, 1100, 120)
    assert h['sample_count'] == 1
    assert h['segments'][0]['state'] == 'unknown'
    assert h['segments'][1]['state'] == 'not_listed'
    s.close()


def test_api_returns_history_without_changing_nicknames(tmp_path, monkeypatch):
    path = tmp_path / 'test.db'
    s = Store(path)
    snapshot(s, 1000)
    snapshot(s, 1120, False)
    s.close()
    monkeypatch.setattr('orbi.api.time.time', lambda: 1200)
    with TestClient(create_app(Settings(database=str(path)), demo=False)) as client:
        client.put(f'/api/devices/{MAC}/nickname', json={'nickname': 'Office TV'}, headers={'X-Orbi-Local': '1'})
        response = client.get(f'/api/devices/{MAC}?hours=4').json()
        assert response['device']['nickname'] == 'Office TV'
        assert response['connection_history']['departures'] == 1
        evidence = response['connection_history']['changes'][0]['observation_id']
        assert client.get(f'/api/observations/{evidence}').status_code == 200
        assert client.get(f'/api/devices/{MAC}?hours=169').status_code == 422
        assert client.get('/api/devices/02:99:00:00:00:01').status_code == 404


def test_history_cap_explicitly_marks_omitted_evidence(tmp_path):
    s = Store(tmp_path / 'test.db')
    with s.db:
        for at in range(6002):
            s.add_observation('devices', {'complete': True, 'devices': [{'mac': MAC}]}, 'fixture', at)
    h = connection_history(s.db, MAC, 0, 0, 6002, 120)
    assert h['truncated'] and h['sample_count'] == 6000
    assert h['segments'][0]['state'] == 'unknown'
    assert h['segments'][0]['end'] == 2
    assert h['arrivals'] == 0
    s.close()
