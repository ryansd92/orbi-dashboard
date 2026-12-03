"""Generate reviewable per-user launchd files. Does not load/install services."""
from pathlib import Path
import plistlib

root = Path(__file__).resolve().parent.parent
destination = root / ".local" / "launchd"
destination.mkdir(mode=0o700, parents=True, exist_ok=True)
for name, command in [("collector", "collect"), ("web", "serve")]:
    data = {
        "Label": f"local.orbi-observer.{name}",
        "ProgramArguments": [str(root / ".venv/bin/orbi"), "--config", str(root / "config.local.toml"), command],
        "WorkingDirectory": str(root), "RunAtLoad": True, "KeepAlive": True,
        "ThrottleInterval": 60, "Umask": 63,
        "StandardOutPath": str(root / ".local" / f"{name}.stdout.log"),
        "StandardErrorPath": str(root / ".local" / f"{name}.stderr.log"),
        "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"},
    }
    path = destination / f"local.orbi-observer.{name}.plist"
    path.write_bytes(plistlib.dumps(data))
    path.chmod(0o600)
print("Generated .local/launchd/*.plist. Review before loading with launchctl; no services installed.")
