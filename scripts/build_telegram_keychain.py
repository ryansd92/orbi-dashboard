"""Build/sign fixed-entry reader and separate setup tool. Never accesses Keychain."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

if sys.platform != "darwin":
    raise SystemExit("The Keychain helper is macOS-only.")
root = Path(__file__).resolve().parent.parent
source = root / "native/OrbiTelegramKeychain.swift"
for name, flags in [("orbi-telegram-keychain", []), ("orbi-telegram-keychain-provision", ["-D", "ORBI_PROVISIONER"])]:
    destination = root / ".local/bin" / name
    stamp = destination.with_suffix(".source-sha256")
    digest = hashlib.sha256(source.read_bytes() + name.encode()).hexdigest()
    if destination.exists() and stamp.exists() and stamp.read_text().strip() == digest:
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(destination)], check=True)
        print(f"{name} already built; preserving its Keychain identity.")
        continue
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = destination.with_suffix(".building")
    try:
        subprocess.run(["/usr/bin/xcrun", "swiftc", "-O", *flags, "-framework", "Security", str(source), "-o", str(temporary)], check=True)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--identifier", "local.orbi-observer." + name, str(temporary)], check=True)
        temporary.chmod(0o700)
        os.replace(temporary, destination)
        stamp.write_text(digest + "\n")
        stamp.chmod(0o600)
        print(f"Built .local/bin/{name}. No Keychain entries accessed.")
    finally:
        temporary.unlink(missing_ok=True)
print("An already-provisioned reader may need local reauthorization after rebuilding.")
