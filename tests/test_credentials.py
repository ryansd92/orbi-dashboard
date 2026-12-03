import json
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.collector import Collector
from orbi.config import Settings, load_settings
from orbi.credentials import router_password
from orbi.parsing import CollectionError
from orbi.transport import RouterTransport


@pytest.fixture
def mock_helper(tmp_path, monkeypatch):
    from orbi import credentials
    helper = tmp_path / 'orbi-keychain'
    helper.write_text('fixture only')
    helper.chmod(0o700)
    monkeypatch.setattr(credentials, 'HELPER', helper)
    monkeypatch.setattr(credentials.sys, 'platform', 'darwin')
    return helper


def test_keychain_lookup_is_fixed_and_secret_stays_off_argv(mock_helper, monkeypatch, capsys):
    calls = []
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=0, stdout=b'fixture-secret-with-spaces ')
    monkeypatch.setattr('orbi.credentials.subprocess.run', run)
    settings = Settings(password_source='keychain')
    assert router_password(settings) == 'fixture-secret-with-spaces '
    argv, options = calls[0]
    assert argv == [str(mock_helper), 'read']
    assert options['input'] is None
    assert options['stdout'] == subprocess.PIPE
    assert options['stderr'] == subprocess.DEVNULL
    assert options['timeout'] == 10
    assert 'fixture-secret' not in repr(argv)
    assert capsys.readouterr().out == ''
    assert settings.password == ''


@pytest.mark.parametrize('status,code', [(20, 'keychain_item_missing'), (21, 'keychain_locked_or_access_denied'), (23, 'keychain_operation_failed'), (2, 'keychain_operation_failed'), (24, 'keychain_locked'), (25, 'keychain_reader_authorization_required'), (26, 'keychain_authorization_cancelled')])
def test_keychain_failures_do_not_fallback_or_leak_output(mock_helper, monkeypatch, status, code):
    monkeypatch.setattr('orbi.credentials.subprocess.run', lambda *a, **kw: SimpleNamespace(returncode=status, stdout=b'do-not-disclose'))
    with pytest.raises(CollectionError, match=code) as error:
        router_password(Settings(password_source='keychain'))
    assert 'do-not-disclose' not in str(error.value)


def test_keychain_timeout_is_bounded_and_safe(mock_helper, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(['helper'], 10, output=b'never-print')
    monkeypatch.setattr('orbi.credentials.subprocess.run', timeout)
    with pytest.raises(CollectionError, match='keychain_unavailable'):
        router_password(Settings(password_source='keychain'))


def test_api_startup_and_config_reads_never_unlock_or_read_keychain(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('The dashboard must never resolve the router password')
    monkeypatch.setattr('orbi.credentials.invoke', forbidden)
    config = tmp_path / 'config.toml'
    config.write_text('password_source="keychain"\npassword=""\ndatabase=' + json.dumps(str(tmp_path / 'db.sqlite3')))
    config.chmod(0o600)
    settings = load_settings(str(config))
    with TestClient(create_app(settings, demo=False)) as client:
        for route in ['/api/overview', '/api/health', '/api/devices']:
            assert client.get(route).status_code == 200


def test_secret_resolved_once_per_transport_and_not_stored_in_settings(monkeypatch):
    calls = []
    monkeypatch.setattr('orbi.transport.router_password', lambda s: calls.append('read') or 'private-fixture')
    client = RouterTransport(Settings(password_source='keychain'))
    monkeypatch.setattr(client, '_soap', lambda *a, **kw: {})
    client.login()
    client.login()
    assert calls == ['read']
    assert client.settings.password == ''
    # A fresh collection session reads the current value, supporting credential rotation.
    next_client = RouterTransport(Settings(password_source='keychain'))
    assert next_client.password() == 'private-fixture'
    assert len(calls) == 2


def test_ambiguous_config_and_untrusted_helper_refused(mock_helper):
    with pytest.raises(ValueError):
        Settings(password_source='keychain', password='file-secret').validate()
    with pytest.raises(ValueError):
        Settings(password_source='arbitrary-service').validate()
    mock_helper.chmod(0o777)
    with pytest.raises(CollectionError, match='keychain_helper_permissions'):
        router_password(Settings(password_source='keychain'))


@pytest.mark.parametrize('code', ['keychain_locked_or_access_denied', 'keychain_locked', 'keychain_reader_authorization_required'])
def test_keychain_failure_is_recorded_once_per_batch_without_router_request(store, monkeypatch, code):
    calls = []
    def fail(settings):
        calls.append('lookup')
        raise CollectionError(code)
    monkeypatch.setattr('orbi.transport.router_password', fail)
    Collector(Settings(password_source='keychain'), store).cycle(force=True)
    assert calls == ['lookup']
    assert {r[0] for r in store.db.execute('SELECT error FROM collection_runs')} == {code}


def test_provisioning_preserves_config_and_writes_no_plaintext(tmp_path, monkeypatch, capsys):
    from orbi.provision import keychain_provision
    config = tmp_path / 'config.toml'
    config.write_text('router_host="172.16.4.1"\npassword="old-fixture"\nlogs_interval=120\n')
    config.chmod(0o600)
    monkeypatch.delenv('ORBI_DATABASE', raising=False)
    monkeypatch.setattr('orbi.provision.sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('orbi.provision.helper_path', lambda **kw: Path('fixture-helper'))
    monkeypatch.setattr('orbi.provision.getpass.getpass', lambda _: 'new-fixture')
    calls = []
    monkeypatch.setattr('orbi.provision.provision_secret', lambda command, secret: calls.append((command, secret)))
    keychain_provision(str(config))
    assert calls == [('store', b'new-fixture')]
    assert 'new-fixture' not in config.read_text()
    assert 'old-fixture' not in config.read_text()
    settings = load_settings(str(config))
    assert settings.password_source == 'keychain' and settings.password == ''
    assert settings.router_host == '172.16.4.1' and settings.logs_interval == 120
    assert config.stat().st_mode & 0o077 == 0
    assert 'new-fixture' not in capsys.readouterr().out


def test_failed_provision_preserves_existing_file(tmp_path, monkeypatch):
    from orbi.provision import keychain_provision
    config = tmp_path / 'config.toml'
    original = 'router_host="172.16.4.1"\npassword="old-fixture"\n'
    config.write_text(original)
    config.chmod(0o600)
    monkeypatch.setattr('orbi.provision.sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('orbi.provision.helper_path', lambda **kw: Path('fixture-helper'))
    monkeypatch.setattr('orbi.provision.getpass.getpass', lambda _: 'new-fixture')
    def fail(*args):
        raise CollectionError('keychain_item_exists')
    monkeypatch.setattr('orbi.provision.provision_secret', fail)
    with pytest.raises(CollectionError):
        keychain_provision(str(config))
    assert config.read_text() == original


def test_runtime_reader_rejects_mutation_commands_without_starting_helper(monkeypatch):
    from orbi.credentials import invoke
    def forbidden(*args, **kwargs):
        raise AssertionError('Reader must not execute a helper for mutations')
    monkeypatch.setattr('orbi.credentials.subprocess.run', forbidden)
    for command in ['store', 'replace', 'delete', 'list', 'authorize']:
        with pytest.raises(CollectionError, match='keychain_command_not_allowed'):
            invoke(command)


def test_provisioning_uses_separate_executable_and_stdin(mock_helper, monkeypatch):
    from orbi.credentials import provision_secret
    provisioner = mock_helper.with_name('orbi-keychain-provision')
    provisioner.write_text('fixture setup tool')
    provisioner.chmod(0o700)
    calls = []
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=0, stdout=b'created')
    monkeypatch.setattr('orbi.credentials.subprocess.run', run)
    provision_secret('store', b'private-fixture')
    assert calls[0][0] == [str(provisioner), 'store']
    assert calls[0][1]['input'] == b'private-fixture'
    assert b'private-fixture' not in str(calls[0][0]).encode()
    with pytest.raises(CollectionError):
        provision_secret('read', b'private-fixture')


def test_authorization_is_attended_and_checks_background_access(mock_helper, monkeypatch, capsys):
    from orbi.credentials import authorize_reader
    monkeypatch.setattr('orbi.credentials.sys.stdin.isatty', lambda: True)
    calls = []
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=0, stdout=b'fixed status only')
    monkeypatch.setattr('orbi.credentials.subprocess.run', run)
    authorize_reader()
    assert [args[0] for args in calls] == [[str(mock_helper), 'authorize'], [str(mock_helper), 'check']]
    assert [args[1]['timeout'] for args in calls] == [120, 10]
    assert all(args[1]['input'] is None for args in calls)
    assert capsys.readouterr().out == ''


def test_authorization_refuses_unattended_caller(monkeypatch):
    from orbi.credentials import authorize_reader
    monkeypatch.setattr('orbi.credentials.sys.stdin.isatty', lambda: False)
    def forbidden(*args, **kwargs):
        raise AssertionError('Must not start interactive helper')
    monkeypatch.setattr('orbi.credentials.subprocess.run', forbidden)
    with pytest.raises(CollectionError, match='local_terminal'):
        authorize_reader()


@pytest.mark.parametrize('statuses,code', [([26], 'keychain_authorization_cancelled'), ([0, 25], 'keychain_reader_authorization_required')])
def test_authorization_does_not_claim_success_without_background_access(mock_helper, monkeypatch, statuses, code):
    from orbi.credentials import authorize_reader
    monkeypatch.setattr('orbi.credentials.sys.stdin.isatty', lambda: True)
    pending = iter(statuses)
    monkeypatch.setattr('orbi.credentials.subprocess.run', lambda *args, **kwargs: SimpleNamespace(returncode=next(pending), stdout=b'no-secret'))
    with pytest.raises(CollectionError, match=code):
        authorize_reader()
