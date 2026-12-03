from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.config import Settings
from orbi.parsing import parse_devices_extended, soap_values
from orbi.topology import topology

ROUTER = '02:00:00:00:01:00'
SAT = '02:00:00:00:01:01'
CLIENT = '02:00:00:00:00:01'


def snapshots(store, node=SAT):
    store.ingest('info', {'model': 'RBR40', 'firmware': 'V2.7.6.6'}, 'fixture', 1000)
    store.ingest('satellites', {'complete': True, 'satellites': [
        {'mac': SAT, 'name': 'Upstairs', 'parent_mac': ROUTER, 'hops': 1}]}, 'fixture', 1005)
    return store.ingest('devices', {'complete': True, 'devices': [
        {'mac': CLIENT, 'name': 'Fixture TV', 'ip': '172.16.4.41', 'connected_orbi_mac': node}]}, 'fixture', 1010)


def test_extended_connection_point_is_selected_and_invalid_values_are_unknown():
    original = (Path(__file__).parent / 'fixtures/devices_extended.xml').read_text()
    for value, expected in [(SAT.lower(), SAT), (SAT.replace(':', '-'), SAT), ('', None),
                            ('00:00:00:00:00:00', None), ('ff:ff:ff:ff:ff:ff', None), ('bad', None)]:
        xml = original.replace('</Name>', f'</Name><ConnAPMAC>{value}</ConnAPMAC>', 1)
        data = parse_devices_extended(soap_values(xml.encode(), 'GetAttachDevice2Response'))
        assert data['devices'][0]['connected_orbi_mac'] == expected
        assert data['devices'][1]['connected_orbi_mac'] is None


def test_mac_join_nicknames_evidence_and_roaming(store):
    first = snapshots(store)
    with store.db:
        store.db.execute('INSERT INTO device_nicknames VALUES(?,?,?)', (CLIENT, 'TV Exercise Room', 1010))
    view = topology(store, 120, 1020)
    assert view['complete'] and not view['stale']
    assert [n['count'] for n in view['nodes']] == [0, 1]
    assert view['nodes'][0]['identity_basis'] == 'one_hop_satellite_parent'
    assert view['nodes'][1]['devices'][0]['nickname'] == 'TV Exercise Room'
    assert view['associations'][CLIENT]['observation_id'] == first
    data = store.latest('devices')['data']
    data['devices'][0]['connected_orbi_mac'] = ROUTER
    store.ingest('devices', data, 'fixture', 1130)
    view = topology(store, 120, 1140)
    assert [n['count'] for n in view['nodes']] == [1, 0]
    assert view['associations'][CLIENT]['node_name'] == 'Orbi Router'
    old = store.decode(store.db.execute('SELECT * FROM observations WHERE id=?', (first,)).fetchone())
    assert old['data']['devices'][0]['connected_orbi_mac'] == SAT


@pytest.mark.parametrize('parent', [None, '02:00:00:99:99:99', 'invalid'])
def test_unknown_never_defaults_to_router_or_implies_zero(store, parent):
    snapshots(store, parent)
    view = topology(store, 120, 1020)
    assert not view['complete'] and len(view['unassigned']) == 1
    assert all(n['count'] is None for n in view['nodes'])
    assert view['associations'][CLIENT]['node_id'] is None


def test_absent_clients_are_not_counted_and_old_data_is_unknown(store):
    snapshots(store)
    old = topology(store, 120, 1400)
    assert old['stale'] and not old['complete']
    assert old['associations'][CLIENT]['state'] == 'stale'
    assert all(n['count'] is None for n in old['nodes'])
    store.ingest('devices', {'complete': True, 'devices': []}, 'fixture', 1130)
    fresh = topology(store, 120, 1140)
    assert CLIENT not in fresh['associations']
    assert [n['count'] for n in fresh['nodes']] == [0, 0]


def test_fresh_clients_do_not_join_stale_or_different_firmware_nodes(store):
    snapshots(store)
    data = store.latest('devices')['data']
    store.ingest('devices', data, 'fixture', 1500)
    view = topology(store, 120, 1510)
    assert not view['stale'] and not view['complete']
    assert len(view['unassigned']) == 1
    store.ingest('info', {'model': 'RBR40', 'firmware': 'new-version'}, 'fixture', 1515)
    store.ingest('devices', data, 'fixture', 1520)
    assert topology(store, 120, 1530)['associations'][CLIENT]['node_id'] is None


def test_router_identity_requires_reviewed_unambiguous_one_hop_parent(store):
    snapshots(store, ROUTER)
    data = store.latest('satellites')['data']
    data['satellites'].append({'mac': '02:00:00:00:01:02', 'parent_mac': '02:00:00:99:99:99', 'hops': 1})
    store.ingest('satellites', data, 'fixture', 1015)
    assert topology(store, 120, 1020)['nodes'][0]['mac'] is None
    data['satellites'] = data['satellites'][:1]
    data['satellites'][0]['hops'] = 2
    store.ingest('satellites', data, 'fixture', 1016)
    assert topology(store, 120, 1020)['nodes'][0]['mac'] is None


def test_api_is_read_only_and_unknown_before_first_sample(store, monkeypatch):
    monkeypatch.setattr('orbi.topology.time.time', lambda: 1020)
    with TestClient(create_app(Settings(database=str(store.path)), demo=False)) as client:
        empty = client.get('/api/topology').json()
        assert empty['stale'] and empty['nodes'][0]['count'] is None
        snapshots(store)
        view = client.get('/api/topology').json()
        assert view['nodes'][1]['count'] == 1
        assert client.get('/api/observations/' + str(view['observation_id'])).status_code == 200
        assert client.post('/api/topology').status_code == 405
