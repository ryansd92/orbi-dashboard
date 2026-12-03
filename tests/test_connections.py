import errno
import ssl
import pytest

from orbi.cli import main
from orbi.collector import Collector
from orbi.config import Settings
from orbi.parsing import CollectionError
from orbi.transport import RouterTransport


@pytest.mark.parametrize('error,code', [
    (OSError(errno.EHOSTUNREACH, 'private-detail'), 'network_unreachable'),
    (OSError(errno.ENETUNREACH, 'private-detail'), 'network_unreachable'),
    (OSError(errno.ECONNREFUSED, 'private-detail'), 'connection_refused'),
    (OSError(errno.EACCES, 'private-detail'), 'network_access_denied'),
    (OSError(errno.EPERM, 'private-detail'), 'network_access_denied'),
    (TimeoutError('private-detail'), 'connection_timeout'),
    (OSError(errno.ECONNRESET, 'private-detail'), 'connection_failed'),
    (ssl.SSLError('private-detail'), 'tls_failed'),
])
def test_connection_errors_are_specific_closed_and_sanitized(monkeypatch, error, code):
    closed = []
    class Connection:
        def __init__(self, *args, **kwargs): pass
        def connect(self): raise error
        def close(self): closed.append(True)
        def request(self, *args, **kwargs): raise AssertionError('No request before connection succeeds')
    monkeypatch.setattr('orbi.transport.http.client.HTTPSConnection', Connection)
    with pytest.raises(CollectionError) as caught:
        RouterTransport(Settings()).request('GET', '/')
    assert caught.value.code == code
    assert 'private-detail' not in str(caught.value)
    assert closed == [True]


@pytest.mark.parametrize('code', ['network_unreachable', 'connection_refused', 'connection_timeout', 'network_access_denied'])
def test_connection_failure_stops_batch_and_backs_off(store, code):
    calls = []
    class FailedTransport:
        def __init__(self, settings): pass
        def login(self):
            calls.append('login')
            raise CollectionError(code)
    collector = Collector(Settings(), store, FailedTransport)
    collector.cycle(force=True)
    assert calls == ['login']
    assert collector.last_failures == {'info': code, 'devices': code}
    assert collector.last_errors == 2
    import time
    assert not collector.due('info', time.time())
    if code == 'network_access_denied':
        assert store.latest('reachability') is None


def test_connection_check_never_resolves_credentials_or_sends_http(tmp_path, monkeypatch, capsys):
    config = tmp_path / 'config.toml'
    config.write_text('password_source="keychain"\n')
    config.chmod(0o600)
    closed = []
    class Connection:
        def close(self): closed.append(True)
    monkeypatch.setattr(RouterTransport, 'connection', lambda self: Connection())
    def forbidden(*args, **kwargs):
        raise AssertionError('No credentials or HTTP requests for connection check')
    monkeypatch.setattr('orbi.credentials.invoke', forbidden)
    monkeypatch.setattr(RouterTransport, 'request', forbidden)
    monkeypatch.setattr('sys.argv', ['orbi', '--config', str(config), 'connection-check'])
    main()
    assert closed == [True]
    assert 'TLS connection succeeded' in capsys.readouterr().out
