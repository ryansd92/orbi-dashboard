import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.collector import Collector
from orbi.config import Settings
from orbi.history import connection_history
from orbi.parsing import CollectionError, parse_satellites, soap_values
from orbi.store import Store

FIXTURE = Path(__file__).parent / 'fixtures/satellites.xml'
MAC = '02:00:00:00:01:01'


def parsed():
    return parse_satellites(soap_values(FIXTURE.read_bytes(), 'GetAllSatellitesResponse'), 'RBR40', 'V2.7.6.6')


def test_selected_fields_and_firmware_specific_status_mapping():
    data = parsed()
    first = data['satellites'][0]
    assert (first['mac'], first['ip'], first['model'], first['firmware']) == (MAC, '172.16.4.2', 'RBW30', 'V2.6.2.6')
    assert first['parent_mac'] == '02:00:00:00:01:00'
    assert first['backhaul_status'] == 'good' and first['connection'] == '5GHz'
    assert first['signal_value'] == -68 and first['signal_unit'] is None
    assert first['hops'] == 1
    assert 'SerialNumber' not in json.dumps(data) and 'SYNTHETIC-NOT-RETAINED' not in json.dumps(data)
    assert 'LightingLED' not in json.dumps(data)
    values = soap_values(FIXTURE.read_bytes(), 'GetAllSatellitesResponse')
    assert parse_satellites(values)['satellites'][0]['backhaul_status'] is None
    assert parse_satellites(values, 'RBR40', 'new-firmware')['satellites'][0]['backhaul_status'] is None
    values['CurrentSatellites'] = values['CurrentSatellites'].replace('<BHConnStatus>2', '<BHConnStatus>999')
    unknown = parse_satellites(values, 'RBR40', 'V2.7.6.6')['satellites'][0]
    assert unknown['backhaul_status'] is None and unknown['backhaul_status_code'] == '999'


def test_missing_values_are_unknown_empty_list_is_valid():
    data = parse_satellites({'CurrentSatellites': f'<CurrentSatellites><satellite><MAC>{MAC}</MAC></satellite></CurrentSatellites>'})
    assert all(value is None for key, value in data['satellites'][0].items() if key != 'mac')
    assert parse_satellites({'CurrentSatellites': '<CurrentSatellites/>'})['satellites'] == []


@pytest.mark.parametrize('xml', [
    '<CurrentSatellites>truncated</CurrentSatellites>',
    '<CurrentSatellites><Device/></CurrentSatellites>',
    '<CurrentSatellites><satellite><MAC>invalid</MAC></satellite></CurrentSatellites>',
    '<CurrentSatellites><satellite><MAC>00:00:00:00:00:00</MAC></satellite></CurrentSatellites>',
    f'<CurrentSatellites><satellite><MAC>{MAC}</MAC><MAC>{MAC}</MAC></satellite></CurrentSatellites>',
    f'<CurrentSatellites><satellite><MAC>{MAC}</MAC></satellite><satellite><MAC>{MAC}</MAC></satellite></CurrentSatellites>',
    f'<CurrentSatellites><satellite><MAC>{MAC}</MAC><nested><value>bad</value></nested></satellite></CurrentSatellites>',
    '<CurrentSatellites>',
])
def test_malformed_or_duplicate_entries_fail_closed(xml):
    with pytest.raises(CollectionError):
        parse_satellites({'CurrentSatellites': xml})


def test_missing_container_is_not_an_empty_list():
    with pytest.raises(CollectionError, match='unexpected_satellite_schema'):
        soap_values(b'<Envelope><GetAllSatellitesResponse/></Envelope>', 'GetAllSatellitesResponse')


def test_inventory_history_is_separate_from_clients_and_survives_failed_reads(tmp_path, monkeypatch):
    path = tmp_path / 'test.db'
    s = Store(path)
    s.ingest('info', {'model': 'RBR40', 'firmware': 'V2.7.6.6'}, 'fixture', 990)
    first = s.ingest('satellites', parsed(), 'fixture', 1000)
    assert s.latest('satellites')['firmware'] == 'V2.7.6.6'
    assert s.db.execute('SELECT count(*) FROM devices').fetchone()[0] == 0
    assert s.db.execute('SELECT count(*) FROM notification_outbox').fetchone()[0] == 0
    with pytest.raises(CollectionError):
        s.ingest('satellites', {'complete': False, 'satellites': []}, 'fixture', 1050)
    assert s.latest('satellites')['id'] == first
    s.ingest('satellites', {'complete': True, 'satellites': [], 'adapter': 'GetAllSatellites'}, 'fixture', 1120)
    s.ingest('satellites', parsed(), 'fixture', 1240)
    h = connection_history(s.db, MAC, 1000, 900, 1800, 120, kind='satellites')
    assert (h['arrivals'], h['departures']) == (1, 1)
    assert h['segments'][-1]['state'] == 'unknown'
    assert s.db.execute('SELECT first_seen,last_seen FROM satellites WHERE mac=?', (MAC,)).fetchone()[:] == (1000, 1240)
    s.close()
    monkeypatch.setattr('orbi.api.time.time', lambda: 1300)
    with TestClient(create_app(Settings(database=str(path), enabled=['info', 'satellites']), demo=False)) as client:
        result = client.get('/api/satellites').json()
        assert result['stale'] is False and result['enabled'] is True
        assert len(result['items']) == 2
        assert result['items'][0]['firmware'] == 'V2.6.2.6'
        detail = client.get(f'/api/satellites/{MAC}?hours=4').json()
        assert detail['satellite']['mac'] == MAC
        assert detail['connection_history']['arrivals'] == 1
        assert client.get('/api/satellites/00:00:00:00:00:00').status_code == 404
        assert client.get(f'/api/satellites/{MAC}?hours=169').status_code == 422
        monkeypatch.setattr('orbi.api.time.time', lambda: 1800)
        assert client.get('/api/satellites').json()['stale'] is True


def test_collector_order_failure_backoff_and_recovery(store):
    class Transport:
        calls = []
        fail = False
        def __init__(self, settings): pass
        def login(self): pass
        def read(self, operation):
            self.calls.append(operation)
            if operation == 'info':
                return {'ModelName': 'RBR40', 'Firmwareversion': 'V2.7.6.6'}
            if self.fail:
                raise CollectionError('unexpected_satellite_schema')
            return soap_values(FIXTURE.read_bytes(), 'GetAllSatellitesResponse')
    collector = Collector(Settings(enabled=['satellites', 'info']).validate(), store, Transport)
    collector.cycle(force=True)
    assert collector.last_errors == 0 and Transport.calls == ['info', 'satellites']
    before = store.latest('satellites')
    assert before['data']['satellites'][0]['backhaul_status'] == 'good'
    Transport.fail = True
    collector.cycle(force=True)
    assert collector.last_failures == {'satellites': 'unexpected_satellite_schema'}
    assert store.latest('satellites')['id'] == before['id']
    assert all(r[0] == 1 for r in store.db.execute('SELECT present FROM satellites'))
    assert not collector.due('satellites', before['at'] + 1800)
    Transport.fail = False
    collector.cycle(force=True)
    assert collector.last_errors == 0
    assert store.latest('satellites')['id'] != before['id']


def test_never_collected_is_unknown_not_zero(tmp_path):
    with TestClient(create_app(Settings(database=str(tmp_path / 'test.db')), demo=False)) as client:
        result = client.get('/api/satellites').json()
        assert result['observation'] is None and result['stale'] is True
        assert result['capability']['state'] == 'untested'
