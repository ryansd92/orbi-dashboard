import copy
import json
from pathlib import Path
import ssl
import time

import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.config import Settings
from orbi.firmware import check_due, fetch_catalog, firmware_status, parse_catalog, version, MAX_BYTES
from orbi.parsing import CollectionError
from orbi.store import Store

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/firmware_catalog.json').read_text())


def payload(data=None):
    return {'returnValue': json.dumps(FIXTURE if data is None else data)}


def catalog(model):
    data = copy.deepcopy(FIXTURE)
    data['productAsset']['product'] = model
    for download in data['Downloads']:
        download['Title'] = download['Title'].replace('RBR40', model)
    return parse_catalog(model, payload(data))


def seed(store, now=1000):
    store.ingest('info', {'model': 'RBR40', 'firmware': 'V2.7.6.6'}, 'soap', now)
    store.ingest('satellites', {'complete': True, 'satellites': [
        {'mac': '02:00:00:00:00:01', 'model': 'RBW30', 'firmware': 'V2.6.2.6', 'name': 'First'},
        {'mac': '02:00:00:00:00:02', 'model': 'RBW30', 'firmware': 'V2.6.2.6', 'name': 'Second'}]}, 'soap', now)


def test_parses_public_latest_and_support_separately():
    result = parse_catalog('RBR40', payload())
    assert result['latest_version'] == 'V2.7.6.6'
    assert result['support_status'] == 'end_of_service'
    assert set(result) == {'model', 'latest_version', 'support_status', 'source_url', 'release_notes_url', 'adapter'}
    data = copy.deepcopy(FIXTURE)
    data['productAsset']['EOLStatus'] = False
    assert parse_catalog('RBR40', payload(data))['support_status'] == 'not_marked_eos'


@pytest.mark.parametrize('mutation', [
    lambda d: d['productAsset'].update(product='RBS40'),
    lambda d: d['productAsset'].update(EOLStatus='true'),
    lambda d: d['meta'].update(code=500),
    lambda d: d['Downloads'][0].update(LatestVersion=False),
    lambda d: d['Downloads'][0].update(LatestVersion='true'),
    lambda d: d['Downloads'][1].update(LatestVersion=True),
    lambda d: d['Downloads'][0].update(Title='RBS40 Firmware Version 2.7.6.6'),
    lambda d: d['Downloads'][0].update(Title='RBR40 Firmware Version 2.7.6.6 Beta'),
    lambda d: d['Downloads'][0].update(Language='de'),
])
def test_ambiguous_or_changed_catalog_is_unknown(mutation):
    data = copy.deepcopy(FIXTURE); mutation(data)
    with pytest.raises(CollectionError, match='catalog_schema_changed'):
        parse_catalog('RBR40', payload(data))


def test_does_not_pick_highest_unmarked_version_or_keep_unsafe_links():
    data = copy.deepcopy(FIXTURE)
    data['Downloads'][1]['Title'] = 'RBR40 Firmware Version 99.0.0.0'
    data['Downloads'][0]['ReleaseNotesKB'] = 'https://evil.example/notes'
    result = parse_catalog('RBR40', payload(data))
    assert result['latest_version'] == 'V2.7.6.6'
    assert result['release_notes_url'] is None
    assert version('V2.7.10.2') > version('2.7.9.100')
    assert version('2.7.6.6-beta') is None


def test_schedule_deduplicates_models_persists_and_recovers(store):
    seed(store); settings = Settings(firmware_checks_enabled=True)
    calls = []
    def fetch(model): calls.append(model); return catalog(model)
    assert check_due(store, settings, fetch=fetch, now=1000)
    assert check_due(store, settings, fetch=fetch, now=1005)
    assert not check_due(store, settings, fetch=fetch, now=1010)
    assert calls == ['RBR40', 'RBW30']  # two satellites share one model check
    reopened = Store(store.path)
    try:
        assert not check_due(reopened, settings, fetch=fetch, now=2000)
    finally: reopened.close()
    def fail(model): raise OSError('sensitive exception text must not be stored')
    assert check_due(store, settings, fetch=fail, now=87400)
    row = dict(store.db.execute("SELECT * FROM firmware_catalog WHERE model='RBR40'").fetchone())
    assert row['error'] == 'catalog_check_failed' and row['checked_at'] == 1000
    assert row['next_attempt_at'] == 91000
    state = firmware_status(store, settings, now=87400)['items'][0]
    assert state['comparison'] == 'unknown' and state['catalog_stale']
    assert state['catalog']['data']['support_status'] == 'end_of_service'
    check_due(store, settings, fetch=fetch, now=91000)
    row = dict(store.db.execute("SELECT * FROM firmware_catalog WHERE model='RBR40'").fetchone())
    assert row['error'] is None and row['failures'] == 0 and row['checked_at'] == 91000


@pytest.mark.parametrize('installed,comparison', [('V2.7.6.6','matches_latest'), ('2.7.5.6','update_available'), ('V2.7.10.2','newer_than_listed'), ('unknown','unknown')])
def test_comparison_and_freshness(store, installed, comparison):
    store.ingest('info', {'model':'RBR40', 'firmware':installed}, 'soap', 1000)
    settings = Settings(firmware_checks_enabled=True)
    check_due(store, settings, fetch=catalog, now=1000)
    node = firmware_status(store, settings, now=1001)['items'][0]
    assert node['comparison'] == comparison
    assert node['catalog']['data']['support_status'] == 'end_of_service'
    assert firmware_status(store, settings, now=1400)['items'][0]['comparison'] == 'unknown'
    assert firmware_status(store, settings, now=0)['items'][0]['comparison'] == 'unknown'
    store.ingest('info', {'model':'RBR40','firmware':installed}, 'soap', 180000)
    assert firmware_status(store, settings, now=180000)['items'][0]['comparison'] == 'unknown'


def test_disabled_demo_and_unreviewed_models_make_no_requests(store, tmp_path):
    seed(store)
    def forbidden(model): raise AssertionError('fetch should not run')
    assert not check_due(store, Settings(), fetch=forbidden, now=1000)
    demo = Store(tmp_path / 'demo.sqlite3', demo=True)
    try:
        seed(demo)
        assert not check_due(demo, Settings(firmware_checks_enabled=True), fetch=forbidden, now=1000)
    finally: demo.close()
    with pytest.raises(CollectionError, match='catalog_model_unreviewed'):
        fetch_catalog('http://127.0.0.1')
    store.ingest('info', {'model':'RBR999','firmware':'V1.0.0.0'}, 'soap', 1100)
    node = firmware_status(store, Settings(firmware_checks_enabled=True), now=1100)['items'][0]
    assert node['comparison'] == 'unknown' and 'not yet supported' in node['reason']


def test_absent_satellite_is_not_reported_as_up_to_date(store):
    seed(store)
    settings = Settings(firmware_checks_enabled=True)
    check_due(store, settings, fetch=catalog, now=1000)
    check_due(store, settings, fetch=catalog, now=1001)
    store.ingest('satellites', {'complete':True,'satellites':[]}, 'soap', 1002)
    satellites = firmware_status(store, settings, now=1003)['items'][1:]
    assert len(satellites) == 2
    assert all(s['comparison'] == 'unknown' and s['installed_stale'] for s in satellites)


def test_https_guest_request_has_no_router_credentials_redirects_or_tls_exceptions(monkeypatch):
    requests = []
    class Response:
        status = 200
        def __init__(self): self.data = json.dumps(payload()).encode()
        def read1(self, n): value, self.data = self.data[:n], self.data[n:]; return value
    class Connection:
        sock = None
        def __init__(self, host, timeout, context):
            assert host == 'www.netgear.com' and timeout == 8
            assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        def request(self, method, path, body, headers): requests.append((method,path,json.loads(body),headers))
        def getresponse(self): return Response()
        def close(self): pass
    monkeypatch.setattr('orbi.firmware.http.client.HTTPSConnection', Connection)
    assert fetch_catalog('RBR40')['latest_version'] == 'V2.7.6.6'
    assert requests[0][2]['params'] == {'productName':'rbr40', 'selectedLanguage':'en_US'}
    assert not {'Authorization','Cookie'} & requests[0][3].keys()
    Response.status = 302
    with pytest.raises(CollectionError, match='catalog_http_error'): fetch_catalog('RBR40')
    assert len(requests) == 2  # one request each; no follow-up redirects
    Response.status = 200
    Response.__init__ = lambda self: setattr(self, 'data', b'x' * (MAX_BYTES+1))
    with pytest.raises(CollectionError, match='catalog_response_too_large'): fetch_catalog('RBR40')


def test_local_api_returns_only_cached_data_and_evidence(store):
    now = time.time(); seed(store, now)
    settings = Settings(database=str(store.path), firmware_checks_enabled=True, password='NEVER-EXPOSE')
    check_due(store, settings, fetch=catalog, now=now)
    with TestClient(create_app(settings, demo=False)) as client:
        response = client.get('/api/firmware')
        assert response.status_code == 200 and 'NEVER-EXPOSE' not in response.text
        result = response.json()
        assert len(result['items']) == 3
        router = result['items'][0]
        assert router['comparison'] == 'matches_latest'
        evidence = client.get('/api/observations/' + str(router['catalog']['observation_id'])).json()
        assert evidence['source'] == 'netgear_public_catalog'
        assert evidence['data']['model'] == 'RBR40'


@pytest.mark.parametrize('kwargs', [{'firmware_checks_enabled':'true'}, {'firmware_check_interval':60}, {'firmware_check_interval':True}, {'firmware_check_interval':604801}])
def test_invalid_settings(kwargs):
    with pytest.raises(ValueError): Settings(**kwargs).validate()


def test_collector_runs_public_check_after_router_auth_failure(store, monkeypatch):
    from orbi.collector import Collector
    from orbi.notifications import Notifier
    import orbi.firmware as module
    seed(store, time.time())
    class FailedRouter:
        def __init__(self, settings): pass
        def login(self): raise CollectionError('authentication_failed')
    settings = Settings(enabled=['info'], firmware_checks_enabled=True)
    original = module.check_due
    monkeypatch.setattr(module, 'check_due', lambda s, cfg: original(s, cfg, fetch=catalog))
    monkeypatch.setattr(Notifier, 'flush', lambda self: None)
    collector = Collector(settings, store, FailedRouter)
    collector.run(once=True)
    assert collector.last_failures == {'info': 'authentication_failed'}
    assert store.db.execute('SELECT count(*) FROM firmware_catalog WHERE error IS NULL').fetchone()[0] == 1


def test_failure_backoff_is_bounded_and_keeps_retrying(store):
    seed(store)
    with store.db: store.db.execute('DELETE FROM satellites')
    settings = Settings(firmware_checks_enabled=True)
    now = 1000
    def fail(model): raise CollectionError('catalog_tls_failed')
    for wait in [3600, 7200, 14400, 28800, 57600, 86400, 86400]:
        assert check_due(store, settings, fetch=fail, now=now)
        row = store.db.execute('SELECT * FROM firmware_catalog').fetchone()
        assert row['next_attempt_at'] == now + wait
        assert row['error'] == 'catalog_tls_failed'
        assert not check_due(store, settings, fetch=fail, now=now + wait - 1)
        now += wait
