"""Legacy local-file provisioning. On macOS use `orbi keychain-provision` instead."""
import getpass
import json
import os
from pathlib import Path

target = Path("config.local.toml")
if target.exists():
    raise SystemExit("config.local.toml already exists; edit it locally to preserve your settings.")
password = getpass.getpass("Orbi admin password (hidden): ")
if not password:
    raise SystemExit("No password entered; no file written.")
text = Path("config.example.toml").read_text().replace('password_source = "keychain"', 'password_source = "file"')
text = text.replace('password = ""', 'password = ' + json.dumps(password))
fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as output:
    output.write(text)
print("Created private config.local.toml. Verify TLS settings locally before collecting.")
