"""Fixed Telegram item via a dedicated read-only native helper."""
import hmac
import os
from pathlib import Path
import stat
import sys

from .credentials import _run
from .parsing import CollectionError

HELPER = Path(__file__).resolve().parent.parent / '.local/bin/orbi-telegram-keychain'


def helper(provision=False):
    if sys.platform != 'darwin':
        raise CollectionError('telegram_keychain_requires_macos')
    path = HELPER.with_name('orbi-telegram-keychain-provision') if provision else HELPER
    try:
        info = path.stat()
        if path.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise CollectionError('telegram_keychain_helper_permissions')
    except OSError:
        raise CollectionError('telegram_keychain_helper_missing') from None
    return path


def invoke(command, payload=None, *, provision=False, attended=False):
    allowed = {'store', 'replace'} if provision else {'authorize'} if attended else {'read', 'check'}
    if command not in allowed or (provision or attended) and not sys.stdin.isatty():
        raise CollectionError('telegram_keychain_command_requires_local_terminal')
    try:
        return _run(helper(provision), command, payload, timeout=120 if provision or attended else 10)
    except CollectionError as error:
        if error.code.startswith('telegram_'):
            raise
        raise CollectionError('telegram_' + error.code) from None


def read_token():
    from .telegram import validate_credentials
    payload = invoke('read')
    try:
        token = payload.decode('utf-8')
        validate_credentials(token, '1')
        return token
    except (UnicodeError, CollectionError):
        raise CollectionError('telegram_keychain_invalid_token') from None


def authorize():
    if not sys.stdin.isatty():
        raise CollectionError('provision_in_your_local_terminal')
    print('Approve orbi-telegram-keychain for the Orbi Observer — Telegram bot token item.', flush=True)
    print('Choose Always Allow if offered. Enter your Mac password only in the macOS dialog.', flush=True)
    invoke('authorize', attended=True)
    # Verify a separate process can read with dialogs disabled.
    invoke('check')


def store_token(token, replace=False):
    if not sys.stdin.isatty():
        raise CollectionError('provision_in_your_local_terminal')
    from .telegram import validate_credentials
    validate_credentials(token, '1')
    helper()
    helper(provision=True)
    try:
        invoke('replace' if replace else 'store', token.encode('utf-8'), provision=True)
    except CollectionError as error:
        if error.code != 'telegram_keychain_item_exists' or replace:
            raise
    try:
        invoke('check')
    except CollectionError as error:
        if error.code not in {'telegram_keychain_reader_authorization_required', 'telegram_keychain_locked_or_access_denied', 'telegram_keychain_locked'}:
            raise
        authorize()
    if not hmac.compare_digest(read_token(), token):
        raise CollectionError('telegram_keychain_token_differs_use_replace_token')
