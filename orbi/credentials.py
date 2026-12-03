"""Server-only credential resolution. No generic Keychain selectors or secret output."""
from pathlib import Path
import os
import stat
import subprocess
import sys

from .parsing import CollectionError

HELPER = Path(__file__).resolve().parent.parent / ".local/bin/orbi-keychain"
ERRORS = {20: "keychain_item_missing", 21: "keychain_locked_or_access_denied",
          22: "keychain_item_exists", 23: "keychain_operation_failed",
          24: "keychain_locked", 25: "keychain_reader_authorization_required",
          26: "keychain_authorization_cancelled"}


def helper_path(provision=False):
    if sys.platform != "darwin":
        raise CollectionError("keychain_requires_macos")
    try:
        path = HELPER.with_name("orbi-keychain-provision") if provision else HELPER
        mode = path.stat()
        if path.is_symlink() or not stat.S_ISREG(mode.st_mode) or mode.st_uid != os.getuid() or mode.st_mode & 0o022:
            raise CollectionError("keychain_helper_permissions")
    except OSError:
        raise CollectionError("keychain_helper_missing") from None
    return path


def invoke(command):
    if command not in {"read", "check"}:
        raise CollectionError("keychain_command_not_allowed")
    return _run(helper_path(), command)


def provision_secret(command, secret):
    if command not in {"store", "replace"}:
        raise CollectionError("keychain_command_not_allowed")
    return _run(helper_path(provision=True), command, secret, timeout=120)


def authorize_reader():
    if not sys.stdin.isatty():
        raise CollectionError("provision_in_your_local_terminal")
    # Inherit terminal stdin so the native helper can independently enforce attendance.
    # Native authorize prints status only; it never returns the secret.
    _run(helper_path(), "authorize", timeout=120)
    # A separate process with dialogs disabled must succeed before reporting success.
    invoke("check")


def _run(path, command, secret=None, timeout=10):
    try:
        result = subprocess.run([str(path), command], input=secret, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=timeout, check=False,
                                env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"})
    except (OSError, subprocess.TimeoutExpired):
        raise CollectionError("keychain_unavailable") from None
    if result.returncode:
        raise CollectionError(ERRORS.get(result.returncode, "keychain_operation_failed"))
    return result.stdout


def router_password(settings):
    if settings.password_source == "file":
        if not settings.password or settings.password == "REPLACE_LOCALLY":
            raise CollectionError("credentials_missing")
        return settings.password
    payload = invoke("read")
    try:
        value = payload.decode("utf-8")
    except UnicodeError:
        raise CollectionError("invalid_keychain_value") from None
    if not value or len(payload) > 8192 or "\0" in value:
        raise CollectionError("invalid_keychain_value")
    return value
