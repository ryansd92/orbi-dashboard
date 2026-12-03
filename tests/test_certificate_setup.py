import hashlib
import ssl

import pytest

from orbi.config import Settings, load_settings
from orbi.parsing import CollectionError
from orbi.provision import trust_certificate
from orbi.transport import RouterTransport


def test_certificate_setup_preserves_keychain_and_config_without_secret_access(tmp_path, monkeypatch):
    config = tmp_path / 'config.toml'
    config.write_text('password_source="keychain"\nrouter_host="172.16.4.1"\ndatabase="original.sqlite3"\n')
    config.chmod(0o600)
    monkeypatch.setenv('ORBI_DATABASE', 'temporary-demo.sqlite3')
    monkeypatch.setattr('orbi.provision.sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda _: ' AB:' * 31 + 'AB ')
    def forbidden(*args, **kwargs):
        raise AssertionError('Certificate setup must not read Keychain')
    monkeypatch.setattr('orbi.credentials.invoke', forbidden)
    trust_certificate(str(config))
    settings = load_settings(str(config), environment_overrides=False)
    assert settings.tls_mode == 'pinned'
    assert settings.certificate_sha256 == 'ab' * 32
    assert settings.password_source == 'keychain' and settings.password == ''
    assert settings.router_host == '172.16.4.1'
    assert settings.database == 'original.sqlite3'
    assert config.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize('fingerprint', ['', 'a' * 40, 'g' * 64, 'a' * 63, 'a' * 65])
def test_invalid_pin_leaves_config_untouched(tmp_path, monkeypatch, fingerprint):
    config = tmp_path / 'config.toml'
    original = 'tls_mode="system"\n'
    config.write_text(original)
    config.chmod(0o600)
    monkeypatch.setattr('orbi.provision.sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda _: fingerprint)
    with pytest.raises(CollectionError, match='invalid_certificate_fingerprint'):
        trust_certificate(str(config))
    assert config.read_text() == original


def test_pin_setup_requires_local_terminal_and_refuses_symlink(tmp_path, monkeypatch):
    config = tmp_path / 'config.toml'
    monkeypatch.setattr('orbi.provision.sys.stdin.isatty', lambda: False)
    with pytest.raises(CollectionError, match='local_terminal'):
        trust_certificate(str(config))
    assert not config.exists()
    target = tmp_path / 'target'
    target.write_text('unchanged')
    config.symlink_to(target)
    monkeypatch.setattr('orbi.provision.sys.stdin.isatty', lambda: True)
    with pytest.raises(CollectionError, match='symlink'):
        trust_certificate(str(config))
    assert target.read_text() == 'unchanged'


def test_pin_checked_on_every_connection_and_system_context_unchanged(monkeypatch):
    certificate = b'synthetic DER fixture'
    connections = []
    contexts = []
    class Socket:
        def getpeercert(self, binary_form=False):
            assert binary_form
            return certificate
    class Connection:
        def __init__(self, host, port, **kwargs):
            assert host == '172.16.0.1' and port == 443
            contexts.append(kwargs['context'])
            self.sock = Socket()
            self.closed = False
            connections.append(self)
        def connect(self): pass
        def close(self): self.closed = True
    monkeypatch.setattr('orbi.transport.http.client.HTTPSConnection', Connection)
    transport = RouterTransport(Settings(tls_mode='pinned', certificate_sha256=hashlib.sha256(certificate).hexdigest()))
    transport.connection().close()
    assert contexts[0].verify_mode == ssl.CERT_NONE
    assert not contexts[0].check_hostname
    certificate = b'changed certificate'
    with pytest.raises(CollectionError, match='certificate_pin_mismatch'):
        transport.connection()
    assert connections[-1].closed
    RouterTransport(Settings()).connection().close()
    assert contexts[-1].verify_mode == ssl.CERT_REQUIRED
    assert contexts[-1].check_hostname
    assert ssl.create_default_context().verify_mode == ssl.CERT_REQUIRED


@pytest.mark.parametrize('host', ['www.orbilogin.net', 'orbilogin.net'])
def test_orbi_hostname_requires_pin_without_insecure_or_ca_fallback(host):
    for mode in ['system', 'insecure']:
        with pytest.raises(ValueError):
            RouterTransport(Settings(router_host=host, tls_mode=mode))
    with pytest.raises(ValueError):
        Settings(router_host=host, tls_mode='pinned').validate()
    assert Settings(router_host=host, tls_mode='pinned', certificate_sha256='ab' * 32).validate()
    with pytest.raises(ValueError):
        Settings(router_host='unrelated.example', tls_mode='pinned', certificate_sha256='ab' * 32).validate()


def test_hostname_pin_mismatch_blocks_all_http_credentials(monkeypatch):
    class Socket:
        def getpeercert(self, binary_form=False): return b'different public site certificate'
    class Connection:
        def __init__(self, host, port, **kwargs):
            assert host == 'www.orbilogin.net'
            self.sock = Socket()
        def connect(self): pass
        def close(self): pass
        def request(self, *args, **kwargs):
            raise AssertionError('No authentication or HTTP before pin match')
    monkeypatch.setattr('orbi.transport.http.client.HTTPSConnection', Connection)
    transport = RouterTransport(Settings(router_host='www.orbilogin.net', tls_mode='pinned', certificate_sha256='ab'*32, password='fixture-only'))
    with pytest.raises(CollectionError, match='certificate_pin_mismatch'):
        transport.read_page('/status.htm')


def test_firefox_refuses_hostname_before_resolving_credentials(monkeypatch):
    import asyncio
    from orbi.browser import read_firefox
    def forbidden(*args, **kwargs): raise AssertionError('Must not read credentials')
    monkeypatch.setattr('orbi.browser.router_password', forbidden)
    settings = Settings(router_host='www.orbilogin.net', tls_mode='pinned', certificate_sha256='ab'*32, firefox_insecure=True)
    with pytest.raises(CollectionError, match='firefox_hostname_pin_unavailable'):
        asyncio.run(read_firefox(settings))
