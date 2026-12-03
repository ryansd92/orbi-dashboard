from fastapi.testclient import TestClient
from orbi.api import create_app
from orbi.config import Settings
from orbi.demo import seed_demo
from orbi.store import Store

def test_empty_local_api_does_not_invent_telemetry_or_leak_credentials(tmp_path):
    settings = Settings(database=str(tmp_path / 'live.sqlite3'), password='DO-NOT-EXPOSE')
    with TestClient(create_app(settings, demo=False)) as client:
        overview = client.get('/api/overview').json()
        assert overview['device_count'] is None
        assert all(overview['stale'].values())
        for path in ['/api/overview', '/api/health', '/api/devices', '/api/events', '/api/configuration', '/api/usage']:
            result = client.get(path)
            assert result.status_code == 200
            assert 'DO-NOT-EXPOSE' not in result.text
            assert 'password' not in result.text
        assert client.get('/api/overview', headers={'Origin': 'https://evil.example'}).status_code == 403
        assert client.get('/api/overview', headers={'Host': 'evil.example'}).status_code == 400
        assert client.post('/api/collect').status_code == 404

def test_fixture_dashboard_search_history_and_evidence(tmp_path):
    path = tmp_path / 'demo.sqlite3'
    seed_demo(path)
    with TestClient(create_app(Settings(database=str(path)), demo=True)) as client:
        overview = client.get('/api/overview').json()
        assert overview['mode'] == 'demo' and overview['device_count'] == 7
        devices = client.get('/api/devices').json()
        assert len(devices['items']) == 8
        device = devices['items'][0]
        assert len(client.get('/api/devices/' + device['mac']).json()['samples']) == 3
        events = client.get('/api/events?q=SYN').json()
        assert events['total'] == 1
        evidence = client.get('/api/observations/' + str(events['items'][0]['observation_id'])).json()
        assert evidence['demo'] == 1 and evidence['source'] == 'fixture'
        assert client.get('/api/events?q=%27%20OR%201=1--').json()['total'] == 0
        assert client.get('/api/events?limit=5000').status_code == 422
        assert len(client.get('/api/configuration').json()['changes']) == 1
        assert len(client.get('/api/usage').json()['samples']) == 121
        assert client.get('/api/observations/999999').status_code == 404

def test_nickname_survives_router_rename_absence_retention_and_reopen(tmp_path):
    path = tmp_path / 'labels.sqlite3'
    settings = Settings(database=str(path))
    mac = '02:AA:00:00:00:01'
    device = {'mac': mac, 'name': 'Router original', 'ip': '172.16.4.9'}
    db = Store(path)
    first = db.ingest('devices', {'devices': [device], 'complete': True}, 'fixture', 1)
    with TestClient(create_app(settings, demo=False)) as client:
        url = f'/api/devices/{mac.lower()}/nickname'
        saved = client.put(url, json={'nickname': '  Sean’s laptop  '}, headers={'X-Orbi-Local': '1'})
        assert saved.status_code == 200
        assert saved.json()['nickname'] == 'Sean’s laptop'
        assert saved.json()['name'] == 'Router original'
        assert client.get(f'/api/observations/{first}').json()['data']['devices'][0]['name'] == 'Router original'
        renamed = {**device, 'name': 'Someone renamed this', 'nickname': 'Router cannot own this field'}
        db.ingest('devices', {'devices': [renamed], 'complete': True}, 'fixture', 200000)
        db.ingest('devices', {'devices': [], 'complete': True}, 'fixture', 200120)
        db.prune(1, now=200120)
    db.close()
    with TestClient(create_app(settings, demo=False)) as client:
        current = client.get(f'/api/devices/{mac}').json()['device']
        assert current['nickname'] == 'Sean’s laptop'
        assert current['name'] == 'Someone renamed this'
        assert current['present'] == 0
        assert current['first_seen'] == 1
        assert client.get('/api/devices').json()['items'][0]['nickname'] == 'Sean’s laptop'
        changed = client.put(url, json={'nickname': 'Work laptop'}, headers={'X-Orbi-Local': '1'})
        assert changed.json()['nickname'] == 'Work laptop'
        cleared = client.put(url, json={'nickname': '   '}, headers={'X-Orbi-Local': '1'})
        assert cleared.json()['nickname'] is None
        assert cleared.json()['name'] == 'Someone renamed this'


def test_nickname_write_validation_and_local_boundary(tmp_path):
    path = tmp_path / 'labels.sqlite3'
    db = Store(path)
    mac = '02:00:00:00:00:01'
    db.ingest('devices', {'devices': [{'mac': mac, 'name': 'Router name'}], 'complete': True}, 'fixture')
    db.close()
    with TestClient(create_app(Settings(database=str(path)), demo=False)) as client:
        url = f'/api/devices/{mac}/nickname'
        headers = {'X-Orbi-Local': '1'}
        assert client.put(url, json={'nickname': 'test'}).status_code == 403
        assert client.put(url, json={'nickname': 'test'}, headers={**headers, 'Origin': 'https://example.com'}).status_code == 403
        for body in [{'nickname': 'x' * 81}, {'nickname': None}, {'nickname': 'two\nlines'}, {'nickname': 'test', 'name': 'Do not change router data'}]:
            assert client.put(url, json=body, headers=headers).status_code == 422
        assert client.put('/api/devices/02:00:00:00:00:99/nickname', json={'nickname': 'Unknown'}, headers=headers).status_code == 404
        # User text is data, never executable SQL or a router operation.
        assert client.put(url, json={'nickname': "O'Brien <office>"}, headers=headers).json()['nickname'] == "O'Brien <office>"
        assert client.get(f'/api/devices/{mac}').json()['device']['name'] == 'Router name'
