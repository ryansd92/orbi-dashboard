import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.collector import Collector
from orbi.config import Settings
from orbi.parsing import CollectionError, parse_devices_extended, soap_values
from orbi.store import Store

FIXTURE = Path(__file__).parent / 'fixtures/devices_extended.xml'


def parsed():
    return parse_devices_extended(soap_values(FIXTURE.read_bytes(), 'GetAttachDevice2Response'))


def test_extended_schema_extracts_only_identification_and_link_fields():
    data = parsed()
    speaker, unknown = data['devices']
    assert data['complete'] and data['adapter'] == 'GetAttachDevice2'
    assert speaker['router_details'] == {'model': 'ZonePlayer ZP100', 'type': 'Smart Speaker', 'brand': 'Sonos', 'name_user_set': True, 'model_user_set': False, 'type_user_set': False}
    assert speaker['link_rate_mbps'] == 72
    assert unknown['name'] is None and unknown['link_rate_mbps'] is None
    assert all(value is None for value in unknown['router_details'].values())
    serialized = json.dumps(data)
    for omitted in ['Upload', 'Download', 'SSID', 'Password', 'fixture-never-retain', 'Never retain']:
        assert omitted not in serialized


def test_explicit_empty_list_is_complete_but_missing_or_malformed_is_not():
    assert parse_devices_extended({'NewAttachDevice': '<NewAttachDevice/>'})['devices'] == []
    for values in [{}, {'NewAttachDevice': ''}, {'NewAttachDevice': '<NewAttachDevice>garbage</NewAttachDevice>'}, {'NewAttachDevice': '<NewAttachDevice><SomethingElse/></NewAttachDevice>'}]:
        with pytest.raises(CollectionError): parse_devices_extended(values)
    for payload in [b'<GetAttachDevice2Response/>', b'<GetAttachDevice2Response><NewAttachDevice/><NewAttachDevice/></GetAttachDevice2Response>']:
        with pytest.raises(CollectionError): soap_values(payload, 'GetAttachDevice2Response')


def test_duplicate_and_invalid_mac_reject_whole_snapshot():
    values = soap_values(FIXTURE.read_bytes(), 'GetAttachDevice2Response')
    for mac in ['02:00:00:00:00:42', 'bad']:
        with pytest.raises(CollectionError):
            parse_devices_extended({'NewAttachDevice': values['NewAttachDevice'].replace('00:11:22:33:44:55', mac)})


def test_details_history_nickname_and_basic_adapter_fallback(tmp_path):
    path = tmp_path / 'data.sqlite3'
    db = Store(path)
    data = parsed()
    mac = data['devices'][0]['mac']
    original = db.ingest('devices', data, 'soap', 100)
    with db.db:
        db.db.execute('INSERT INTO device_nicknames VALUES(?,?,?)', (mac, 'Kitchen music', 100))
    changed = parsed()
    changed['devices'][0]['router_details']['model'] = 'Router corrected model'
    changed['devices'][0]['router_details']['model_user_set'] = True
    current = db.ingest('devices', changed, 'soap', 200)
    assert db.latest('devices')['data']['devices'][0]['router_details']['model'] == 'Router corrected model'
    assert json.loads(db.db.execute('SELECT data FROM observations WHERE id=?', (original,)).fetchone()[0])['devices'][0]['router_details']['model'] == 'ZonePlayer ZP100'
    basic = {k: v for k, v in data['devices'][0].items() if k != 'router_details'}
    db.ingest('devices', {'devices': [basic], 'complete': True}, 'soap', 300)
    db.close()
    with TestClient(create_app(Settings(database=str(path)), demo=False)) as client:
        device = client.get(f'/api/devices/{mac}').json()['device']
        assert device['nickname'] == 'Kitchen music'
        assert device['device_model'] == 'Router corrected model'
        assert device['device_type'] == 'Smart Speaker'
        assert device['device_brand'] == 'Sonos'
        assert device['model_user_set'] == 1
        assert device['details_observed_at'] == 200 and device['last_seen'] == 300
        assert device['details_observation_id'] == current
        saved = client.put(f'/api/devices/{mac}/nickname', json={'nickname': 'Music'}, headers={'X-Orbi-Local': '1'}).json()
        assert saved['device_model'] == 'Router corrected model'
        assert 'fixture-never-retain' not in json.dumps(device)


def test_details_retention_keeps_provenance_time_without_broken_evidence(store):
    data = parsed()
    store.ingest('devices', data, 'soap', 1)
    basic = {k: v for k, v in data['devices'][0].items() if k != 'router_details'}
    store.ingest('devices', {'devices': [basic], 'complete': True}, 'soap', 200000)
    store.prune(1, now=200000)
    row = store.db.execute('SELECT * FROM device_details LIMIT 1').fetchone()
    assert row['observed_at'] == 1 and row['observation_id'] is None


def test_extended_adapter_uses_one_reviewed_getter_and_preserves_failure_state(store):
    calls = []
    class Transport:
        def __init__(self, settings): pass
        def login(self): calls.append('login')
        def read(self, operation):
            calls.append(operation)
            return soap_values(FIXTURE.read_bytes(), 'GetAttachDevice2Response')
    collector = Collector(Settings(enabled=['devices'], devices_adapter='extended'), store, Transport)
    collector.cycle(force=True)
    assert calls == ['login', 'devices_extended']
    assert store.db.execute('SELECT COUNT(*) FROM device_details').fetchone()[0] == 2
    class Broken(Transport):
        def read(self, operation): return {'NewAttachDevice': 'invalid'}
    collector.transport_factory = Broken
    collector.cycle(force=True)
    assert collector.last_errors == 1
    assert store.db.execute('SELECT SUM(present) FROM devices').fetchone()[0] == 2
    assert store.latest('devices')['data'] == parsed()


def test_adapter_change_invalidates_old_ui_verification(store):
    store.ingest('info', {'model': 'RBR40', 'firmware': 'v1'}, 'soap', 1)
    store.ingest('devices', {'devices': [], 'complete': True}, 'soap', 2)
    with store.db:
        store.db.execute("UPDATE capabilities SET state='verified',verified_firmware='v1' WHERE name='devices'")
    store.ingest('devices', parsed(), 'soap', 3)
    assert store.db.execute("SELECT state FROM capabilities WHERE name='devices'").fetchone()[0] == 'supported_unverified'
