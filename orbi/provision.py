"""Interactive, local-only provisioning. Password never enters argv or configuration."""
from dataclasses import asdict
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from .config import load_settings
from .credentials import helper_path, provision_secret
from .parsing import CollectionError


def keychain_provision(config=None, replace=False):
    if not sys.stdin.isatty():
        raise CollectionError("provision_in_your_local_terminal")
    helper_path()  # Fail before prompting if the signed helper has not been built.
    helper_path(provision=True)
    path = Path(config or os.environ.get("ORBI_CONFIG", "config.local.toml")).expanduser()
    if path.is_symlink():
        raise CollectionError("provision_config_symlink_refused")
    settings = load_settings(str(path), environment_overrides=False)
    password = getpass.getpass("Orbi admin password for Keychain (hidden): ")
    if not password:
        raise CollectionError("credentials_missing")
    if len(password.encode("utf-8")) > 8192 or "\0" in password:
        raise CollectionError("invalid_keychain_value")
    # Only stdin is secret. The native helper creates/replaces exactly the Orbi item.
    provision_secret("replace" if replace else "store", password.encode("utf-8"))
    del password
    settings.password_source = "keychain"
    settings.password = ""
    save_local_settings(path, settings)
    print("Orbi password saved in Keychain. Local config selects Keychain and contains no password.")
    print("Existing configuration values were preserved. Verify TLS before collecting.")
    print("Next run .venv/bin/orbi credential-authorize to approve the separate reader in macOS.")


def trust_certificate(config=None):
    """Pin an independently inspected certificate; never auto-trust a network peer."""
    if not sys.stdin.isatty():
        raise CollectionError("provision_in_your_local_terminal")
    path = Path(config or os.environ.get("ORBI_CONFIG", "config.local.toml")).expanduser()
    if path.is_symlink():
        raise CollectionError("provision_config_symlink_refused")
    settings = load_settings(str(path), environment_overrides=False)
    print(f"Pin the router certificate for https://{settings.router_host}:{settings.router_port}.")
    print("In your working Firefox router session, open the site's certificate details.")
    print("Copy the SHA-256 fingerprint of the router's leaf certificate (not an issuer certificate).")
    print("This command saves that fingerprint; it does not contact the router or read Keychain.")
    try:
        value = input("Paste the SHA-256 fingerprint from Firefox: ")
    except EOFError:
        raise CollectionError("certificate_fingerprint_required") from None
    fingerprint = re.sub(r"[\s:]", "", value).lower()
    if not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
        raise CollectionError("invalid_certificate_fingerprint_use_sha256")
    settings.tls_mode = "pinned"
    settings.certificate_sha256 = fingerprint
    save_local_settings(path, settings)
    print("Certificate pin saved. Each router connection must match before credentials are sent.")
    print("Live TLS compatibility still needs a successful collection run.")


def save_local_settings(path, settings):
    if path.is_symlink():
        raise CollectionError("provision_config_symlink_refused")
    settings.validate()
    values = asdict(settings)
    text = "# Private local settings. Do not share or commit this file.\n"
    text += "\n".join(f"{key} = {json.dumps(value, ensure_ascii=True)}" for key, value in values.items()) + "\n"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        fd, name = tempfile.mkstemp(prefix=".orbi-config-", dir=path.parent)
        temporary = Path(name)
        with os.fdopen(fd, "w") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
