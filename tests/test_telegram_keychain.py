import json
from pathlib import Path

import pytest

from orbi.config import Settings
from orbi.parsing import CollectionError
from orbi.telegram import load_credentials
from orbi import telegram_keychain as keychain

TOKEN = '123456789:' + 'x' * 35


def test_keychain_source_has_no_plaintext_fallback(tmp_path, monkeypatch):
    settings = Settings(database=str(tmp_path / 'test.sqlite3'))
    path = tmp_path / 'telegram.json'
    path.write_text(json.dumps({'token_source': 'keychain', 'chat_id': '123456'}))
    path.chmod(0o600)
    monkeypatch.setattr(keychain, 'read_token', lambda: TOKEN)
    assert load_credentials(settings) == (TOKEN, '123456')
    def locked():
        raise CollectionError('telegram_keychain_locked')
    monkeypatch.setattr(keychain, 'read_token', locked)
    with pytest.raises(CollectionError, match='telegram_keychain_locked'):
        load_credentials(settings)
    path.write_text(json.dumps({'token_source': 'keychain', 'chat_id': '123456', 'bot_token': TOKEN}))
    with pytest.raises(CollectionError, match='telegram_keychain_metadata_contains_token'):
        load_credentials(settings)


def test_provision_checks_background_read_and_token_without_printing(monkeypatch, capsys):
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    monkeypatch.setattr(keychain, 'helper', lambda provision=False: Path('/fake/reader'))
    calls = []
    checks = 0
    def run(path, command, secret=None, timeout=10):
        nonlocal checks
        calls.append((command, secret, timeout))
        if command == 'check':
            checks += 1
            if checks == 1:
                raise CollectionError('keychain_reader_authorization_required')
        return TOKEN.encode() if command == 'read' else b'OK'
    monkeypatch.setattr(keychain, '_run', run)
    keychain.store_token(TOKEN)
    assert [c[0] for c in calls] == ['store', 'check', 'authorize', 'check', 'read']
    assert calls[0][1] == TOKEN.encode() and calls[0][2] == 120
    assert TOKEN not in capsys.readouterr().out


def test_existing_token_never_replaced_without_explicit_flag(monkeypatch):
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    monkeypatch.setattr(keychain, 'helper', lambda provision=False: Path('/fake/reader'))
    calls = []
    def invoke(command, *args, **kwargs):
        calls.append(command)
        if command == 'store':
            raise CollectionError('telegram_keychain_item_exists')
    monkeypatch.setattr(keychain, 'invoke', invoke)
    monkeypatch.setattr(keychain, 'read_token', lambda: '123456789:' + 'y' * 35)
    with pytest.raises(CollectionError, match='telegram_keychain_token_differs_use_replace_token'):
        keychain.store_token(TOKEN)
    assert calls == ['store', 'check']
    calls.clear()
    monkeypatch.setattr(keychain, 'read_token', lambda: TOKEN)
    keychain.store_token(TOKEN, replace=True)
    assert calls == ['replace', 'check']


def test_helper_is_fixed_private_owned_file_and_no_unattended_setup(tmp_path, monkeypatch):
    monkeypatch.setattr('sys.platform', 'darwin')
    path = tmp_path / 'orbi-telegram-keychain'
    path.write_text('fixture')
    path.chmod(0o700)
    monkeypatch.setattr(keychain, 'HELPER', path)
    assert keychain.helper() == path
    path.chmod(0o722)
    with pytest.raises(CollectionError, match='telegram_keychain_helper_permissions'):
        keychain.helper()
    path.chmod(0o700)
    monkeypatch.setattr('sys.stdin.isatty', lambda: False)
    with pytest.raises(CollectionError):
        keychain.store_token(TOKEN)
    with pytest.raises(CollectionError):
        keychain.authorize()
    with pytest.raises(CollectionError):
        keychain.invoke('list')
    with pytest.raises(CollectionError):
        keychain.invoke('replace', TOKEN.encode())


def test_read_error_is_safe_and_token_validation_is_required(monkeypatch):
    monkeypatch.setattr(keychain, 'helper', lambda provision=False: Path('/fake/reader'))
    def run(*args, **kwargs):
        raise CollectionError('keychain_locked')
    monkeypatch.setattr(keychain, '_run', run)
    with pytest.raises(CollectionError, match='telegram_keychain_locked'):
        keychain.read_token()
    monkeypatch.setattr(keychain, '_run', lambda *args, **kwargs: b'invalid')
    with pytest.raises(CollectionError, match='telegram_keychain_invalid_token'):
        keychain.read_token()
