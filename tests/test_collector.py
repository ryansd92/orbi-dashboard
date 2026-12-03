import time
import pytest
from orbi.collector import Collector
from orbi.config import Settings, load_settings
from orbi.parsing import CollectionError
from orbi.transport import RouterTransport, readonly_page, OPERATIONS

class FakeTransport:
    reads = []
    def __init__(self, settings): pass
    def login(self): pass
    def read(self, operation):
        self.reads.append(operation)
        if operation == 'info': return {'ModelName': 'RBR40', 'Firmwareversion': 'V2.7.6.6'}
        if operation == 'devices': return {'NewAttachDevice': '0'}
        if operation == 'traffic_enabled': return {'NewTrafficMeterEnable': '0'}
        raise AssertionError(operation)

def test_allowlist_pass_preserves_disabled_meter_and_no_dangerous_calls(store):
    FakeTransport.reads = []
    collector = Collector(Settings(enabled=['info', 'devices', 'traffic']), store, FakeTransport)
    collector.cycle(force=True)
    assert FakeTransport.reads == ['info', 'devices', 'traffic_enabled']
    assert store.latest('devices')['data']['devices'] == []
    assert store.db.execute("SELECT error FROM collection_runs WHERE group_name='traffic'").fetchone()[0] == 'traffic_meter_disabled'
    assert not any('Set' in action or 'Bandwidth' in action or 'Reboot' in action for _, action in OPERATIONS.values())

def test_fatal_auth_failure_stops_repeated_login_and_recovers(store):
    class Failed(FakeTransport):
        calls = 0
        def login(self):
            Failed.calls += 1
            raise CollectionError('authentication_failed')
    collector = Collector(Settings(enabled=['info', 'devices']), store, Failed)
    collector.cycle(force=True)
    assert Failed.calls == 1
    assert not collector.due('info', time.time())
    assert store.latest('reachability') is None
    collector.transport_factory = FakeTransport
    collector.cycle(force=True)
    assert store.latest('info')['data']['model'] == 'RBR40'
    assert store.db.execute("SELECT status FROM collection_runs ORDER BY id DESC LIMIT 1").fetchone()[0] == 'ok'

def test_unsupported_is_distinct_from_transient_failure(store):
    class Unsupported(FakeTransport):
        def read(self, operation): raise CollectionError('unsupported')
    Collector(Settings(enabled=['info']), store, Unsupported).cycle(force=True)
    assert store.db.execute("SELECT state FROM capabilities WHERE name='info'").fetchone()[0] == 'unsupported'

def test_arbitrary_operations_and_unsafe_pages_refused():
    client = RouterTransport(Settings())
    with pytest.raises(CollectionError): client.read('reboot')
    for path in ['/apply.cgi', '/clear.htm', '/page.htm?token=x', 'https://elsewhere/page.htm', '/../page.htm']:
        with pytest.raises(CollectionError): readonly_page(path)
    assert readonly_page('/FW_log.htm') == '/FW_log.htm'

def test_tls_pin_checked_before_any_http_or_credentials(monkeypatch):
    sent = []
    class Socket:
        def getpeercert(self, binary_form=False): return b'wrong certificate'
    class Connection:
        def __init__(self, *args, **kwargs): self.sock = Socket()
        def connect(self): pass
        def close(self): pass
        def request(self, *args, **kwargs): sent.append(args)
    monkeypatch.setattr('orbi.transport.http.client.HTTPSConnection', Connection)
    transport = RouterTransport(Settings(tls_mode='pinned', certificate_sha256='a' * 64, password='never-send'))
    with pytest.raises(CollectionError, match='certificate_pin_mismatch'):
        transport.login()
    assert sent == []

def test_strict_config_and_permissions(tmp_path):
    config = tmp_path / 'private.toml'
    config.write_text('password="do not print"\nrouter_host="172.16.4.1"\n')
    config.chmod(0o644)
    with pytest.raises(ValueError): load_settings(str(config))
    config.chmod(0o600)
    assert load_settings(str(config)).router_host == '172.16.4.1'
    assert 'do not print' not in repr(load_settings(str(config)))
    with pytest.raises(ValueError): Settings(router_host='8.8.8.8').validate()
    with pytest.raises(ValueError): Settings(tls_mode='pinned').validate()
    with pytest.raises(ValueError): Settings(status_interval=1).validate()
    with pytest.raises(ValueError): Settings(firefox_insecure='false').validate()

def test_soap_xml_escaping_and_legacy_auth_response(monkeypatch):
    sent = []
    transport = RouterTransport(Settings(username='admin', password='secret<&>'))
    def request(method, path, body, headers):
        sent.append((method, path, body, headers))
        return b'<Envelope><Body><ResponseCode>000</ResponseCode></Body></Envelope>'
    monkeypatch.setattr(transport, 'request', request)
    transport.login()
    assert sent[0][0:2] == ('POST', '/soap/server_sa/')
    assert b'secret&lt;&amp;&gt;' in sent[0][2]
    assert sent[0][3]['SOAPAction'].endswith('#SOAPLogin')
    with pytest.raises(CollectionError, match='operation_not_allowlisted'):
        transport._soap('DeviceConfig', 'Reboot')

def test_manual_ui_verification_records_evidence_without_storing_input(store, tmp_path, monkeypatch, capsys):
    import json
    from orbi.cli import main
    observed = {'model': 'RBR40', 'firmware': 'V2.7.6.6'}
    obs = store.ingest('info', observed, 'soap')
    config = tmp_path / 'private.toml'
    config.write_text('database=' + json.dumps(str(store.path)) + '\npassword="never-print-this"\n')
    config.chmod(0o600)
    evidence = tmp_path / 'ui.json'
    evidence.write_text(json.dumps(observed))
    monkeypatch.setattr('sys.argv', ['orbi', '--config', str(config), 'verify', '--observation', str(obs), '--ui-json', str(evidence), '--page', '/status.htm'])
    main()
    assert 'never-print-this' not in capsys.readouterr().out
    assert store.db.execute("SELECT state FROM capabilities WHERE name='info'").fetchone()[0] == 'verified'
    verification = store.latest('verification')
    assert verification['data']['observation_id'] == obs
    assert verification['data']['matched_fields'] == ['firmware', 'model']
    assert 'model' not in verification['data']
