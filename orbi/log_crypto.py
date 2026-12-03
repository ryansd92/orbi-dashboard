"""Authenticated encryption for log contents; key material never reaches SQLite."""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import stat
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .credentials import _run
from .parsing import CollectionError

PREFIX = 'orbi-log:v1:'
HELPER = Path(__file__).resolve().parent.parent / '.local/bin/orbi-log-keychain'


def helper(provision=False):
    if sys.platform != 'darwin':
        raise CollectionError('log_key_requires_macos')
    path = HELPER.with_name('orbi-log-keychain-provision') if provision else HELPER
    try:
        mode = path.stat()
        if path.is_symlink() or not stat.S_ISREG(mode.st_mode) or mode.st_uid != os.getuid() or mode.st_mode & 0o022:
            raise CollectionError('log_key_helper_permissions')
    except OSError:
        raise CollectionError('log_key_helper_missing') from None
    return path


def keychain_key():
    try:
        value = _run(helper(), 'read')
        key = base64.b64decode(value, validate=True)
        if len(key) != 32:
            raise ValueError()
        return key
    except CollectionError:
        raise CollectionError('log_key_unavailable') from None
    except Exception:
        raise CollectionError('log_key_invalid') from None


class LogCipher:
    def __init__(self, key_provider=keychain_key):
        self.provider = key_provider
        self._key = None

    def key(self):
        if self._key is None:
            self._key = self.provider()
            if len(self._key) != 32:
                raise CollectionError('log_key_invalid')
        return self._key

    def encrypt(self, value, context):
        nonce = os.urandom(12)
        key = self.key()
        content = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        cipher = AESGCM(key).encrypt(nonce, content, context.encode())
        return PREFIX + hashlib.sha256(key).hexdigest()[:16] + ':' + base64.b64encode(nonce+cipher).decode()

    def fingerprint(self, message):
        return hmac.new(self.key(), b'orbi-log-dedupe-v1\0'+message.encode(), hashlib.sha256).hexdigest()

    def decrypt(self, value, context):
        key = self.key()
        try:
            if not value.startswith(PREFIX):
                raise ValueError()
            key_id, encoded = value[len(PREFIX):].split(':', 1)
            if key_id != hashlib.sha256(key).hexdigest()[:16]:
                raise ValueError()
            raw = base64.b64decode(encoded, validate=True)
            return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], context.encode()))
        except Exception:
            raise CollectionError('log_decryption_failed') from None


def setup_logs(config=None):
    """Local attended setup only; never silently replace an encryption key."""
    from .config import load_settings
    from .provision import save_local_settings
    if not sys.stdin.isatty():
        raise CollectionError('provision_in_your_local_terminal')
    path = Path(config or os.environ.get('ORBI_CONFIG', 'config.local.toml')).expanduser()
    settings = load_settings(str(path), environment_overrides=False)
    from .store import Store, collector_lock
    with collector_lock(Path(settings.database).parent / 'collector.lock'):
        reader = helper()
        try:
            _run(reader, 'check')
        except CollectionError as error:
            if error.code == 'keychain_item_missing':
                # A missing key with existing encrypted data must never be replaced.
                store = Store(settings.database)
                try:
                    if (store.db.execute("SELECT 1 FROM observations WHERE kind='logs'").fetchone()
                            or store.db.execute("SELECT 1 FROM metadata WHERE key='log_key_check'").fetchone()):
                        raise CollectionError('log_key_missing_restore_existing_key')
                finally:
                    store.close()
                _run(helper(provision=True), 'store', base64.b64encode(os.urandom(32)), timeout=120)
            elif error.code not in {'keychain_reader_authorization_required', 'keychain_locked_or_access_denied', 'keychain_locked'}:
                raise
            print('Approve orbi-log-keychain for the encrypted router logs item in the macOS dialog.', flush=True)
            print('Choose Always Allow if offered. Enter your Mac password only in the macOS dialog.', flush=True)
            _run(reader, 'authorize', timeout=120)
        cipher = LogCipher()
        store = Store(settings.database, log_cipher=cipher)
        try:
            store.prepare_log_encryption()
        finally:
            store.close()
        if 'logs' not in settings.enabled:
            settings.enabled.append('logs')
        settings.logs_adapter = 'soap'
        save_local_settings(path, settings)
    print('Encrypted router log collection enabled. No key or log contents displayed.')
    print('Start make dev in your terminal. Logs will be collected every configured log interval.')
