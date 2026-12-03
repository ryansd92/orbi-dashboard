"""Opt-in Telegram delivery; token stays server-side in Keychain by default."""
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import sys
import tempfile
import time

from .parsing import CollectionError


def validate_credentials(token, chat):
    if not isinstance(token, str) or not re.fullmatch(r'[0-9]{5,20}:[A-Za-z0-9_-]{20,100}', token):
        raise CollectionError('telegram_invalid_token')
    if not re.fullmatch(r'[1-9][0-9]{0,19}', str(chat)):
        raise CollectionError('telegram_private_chat_required')
    return token, str(chat)


def credentials_path(settings):
    return Path(settings.database).expanduser().parent / 'telegram.json'


def load_credentials(settings):
    path = credentials_path(settings)
    try:
        info = path.stat()
        if path.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 8192:
            raise CollectionError('telegram_credentials_permissions')
        value = json.loads(path.read_text())
        source = value.get('token_source', 'file')  # Existing opt-in file setups remain readable.
        if source == 'keychain':
            if 'bot_token' in value:
                raise CollectionError('telegram_keychain_metadata_contains_token')
            from .telegram_keychain import read_token
            token = read_token()
        elif source == 'file':
            token = value['bot_token']
        else:
            raise CollectionError('telegram_unknown_token_source')
        return validate_credentials(token, value['chat_id'])
    except CollectionError:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise CollectionError('telegram_credentials_unavailable') from None


class TelegramClient:
    def __init__(self, token, chat):
        self.token, self.chat = validate_credentials(token, chat)

    def request(self, method, payload):
        if method not in {'getMe', 'getUpdates', 'sendMessage'}:
            raise CollectionError('telegram_method_not_allowed')
        # Independent system-validated TLS. Router certificate exceptions never apply.
        connection = http.client.HTTPSConnection('api.telegram.org', timeout=8, context=ssl.create_default_context())
        try:
            body = json.dumps(payload).encode()
            connection.request('POST', f'/bot{self.token}/{method}', body,
                               {'Content-Type': 'application/json', 'Content-Length': str(len(body))})
            response = connection.getresponse()
            if 300 <= response.status < 400:
                raise CollectionError('telegram_response_refused')
            deadline = time.monotonic() + 8
            chunks, length = [], 0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CollectionError('telegram_response_timeout')
                if connection.sock:
                    connection.sock.settimeout(remaining)
                chunk = response.read1(min(65536, 1024 * 1024 + 1 - length))
                if not chunk:
                    break
                chunks.append(chunk)
                length += len(chunk)
                if length > 1024 * 1024:
                    raise CollectionError('telegram_response_refused')
            raw = b''.join(chunks)
            value = json.loads(raw)
            if response.status != 200 or value.get('ok') is not True:
                code = value.get('error_code', response.status)
                error = CollectionError({401: 'telegram_unauthorized', 403: 'telegram_forbidden',
                                         429: 'telegram_rate_limited', 409: 'telegram_updates_conflict'}.get(code, 'telegram_request_failed'))
                retry = value.get('parameters', {}).get('retry_after', 0)
                error.retry_after = retry if type(retry) is int and retry > 0 else 0
                raise error
            return value['result']
        except CollectionError:
            raise
        except Exception:
            # Raw HTTP/library exceptions can contain the token-bearing path.
            raise CollectionError('telegram_connection_or_response_failed') from None
        finally:
            connection.close()

    def send(self, text):
        result = self.request('sendMessage', {'chat_id': self.chat, 'text': text,
                                              'link_preview_options': {'is_disabled': True}})
        if not isinstance(result, dict) or type(result.get('message_id')) is not int:
            raise CollectionError('telegram_unconfirmed_delivery')


def paired_chat(updates, challenge):
    matches = set()
    if not isinstance(updates, list):
        raise CollectionError('telegram_unexpected_updates')
    for update in updates:
        message = update.get('message', {})
        chat = message.get('chat', {})
        sender = message.get('from', {})
        if (message.get('text') == f'/start {challenge}' and chat.get('type') == 'private'
                and not sender.get('is_bot', True) and sender.get('id') == chat.get('id')):
            matches.add(str(chat['id']))
    if len(matches) != 1:
        raise CollectionError('telegram_pairing_message_not_found')
    return matches.pop()


def setup(config=None, token_source='keychain', replace_token=False):
    from .config import load_settings
    from .provision import save_local_settings
    from .store import collector_lock, Store
    if not sys.stdin.isatty():
        raise CollectionError('provision_in_your_local_terminal')
    if token_source not in {'keychain', 'file'} or replace_token and token_source != 'keychain':
        raise CollectionError('telegram_invalid_token_source')
    path = Path(config or os.environ.get('ORBI_CONFIG', 'config.local.toml')).expanduser()
    settings = load_settings(str(path), environment_overrides=False)
    if 'devices' not in settings.enabled:
        raise CollectionError('telegram_device_collection_required')
    if path.is_symlink():
        raise CollectionError('provision_config_symlink_refused')
    with collector_lock(Path(settings.database).parent / 'collector.lock'):
        destination = credentials_path(settings)
        if destination.is_symlink():
            raise CollectionError('telegram_credentials_permissions')
        if token_source == 'keychain':
            from .telegram_keychain import helper
            helper()
            helper(provision=True)
        print('Use a dedicated bot created with @BotFather. Token input is hidden.')
        print('Alerts send device name/nickname, IP, MAC and observation time to your private Telegram chat.')
        print('The token will be stored in its dedicated macOS Keychain item.' if token_source == 'keychain'
              else f'The token will be stored in {destination}, with owner-only permissions.')
        token = getpass.getpass('Telegram bot token (hidden): ').strip()
        client = TelegramClient(token, '1')  # No messages sent during pairing.
        bot = client.request('getMe', {})
        username = bot.get('username', '')
        if bot.get('is_bot') is not True or not re.fullmatch(r'[A-Za-z0-9_]{5,32}', username):
            raise CollectionError('telegram_invalid_bot')
        challenge = secrets.token_hex(12)
        print(f'Open https://t.me/{username} and send this exact message:')
        print(f'/start {challenge}')
        input('After sending it in Telegram, press Enter here: ')
        chat = paired_chat(client.request('getUpdates', {'timeout': 0, 'limit': 100, 'allowed_updates': ['message']}), challenge)
        validate_credentials(token, chat)
        if token_source == 'keychain':
            from .telegram_keychain import store_token
            store_token(token, replace_token)
        metadata = {'token_source': token_source, 'chat_id': chat}
        if token_source == 'file':
            metadata['bot_token'] = token
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(prefix='.telegram-', dir=destination.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(fd, 'w') as file:
                json.dump(metadata, file)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        settings.telegram_enabled = True
        save_local_settings(path, settings)
        store = Store(settings.database)
        try:
            with store.db:
                store.db.execute("DELETE FROM metadata WHERE key IN ('telegram_checkpoint','telegram_health','telegram_next_attempt_at')")
                store.db.execute("UPDATE notification_outbox SET status='cancelled',error='setup_reset' WHERE status='pending'")
        finally:
            store.close()
    print('Telegram paired. No router contacted and no alerts replayed.')
    print('Next: orbi telegram-test, then start make dev yourself. The first device snapshot establishes a quiet baseline.')
