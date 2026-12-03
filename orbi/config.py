from dataclasses import dataclass, field
from pathlib import Path
import ipaddress
import os
import re
import tomllib
from zoneinfo import ZoneInfo

ROUTER_HOSTNAMES = {"www.orbilogin.net", "orbilogin.net"}


@dataclass(repr=False)
class Settings:
    router_host: str = "172.16.0.1"
    router_port: int = 443
    username: str = "admin"
    password: str = ""
    password_source: str = "file"
    database: str = ".local/orbi.sqlite3"
    router_timezone: str = ""
    tls_mode: str = "system"
    certificate_sha256: str = ""
    soap_login: str = "v2"
    devices_adapter: str = "basic"
    enabled: list[str] = field(default_factory=lambda: ["info", "devices"])
    logs_interval: int = 60
    status_interval: int = 120
    config_interval: int = 3600
    retention_days: int = 90
    timeout: int = 8
    logs_adapter: str = "soap"
    logs_path: str = ""
    logs_selector: str = "textarea"
    logs_newest_first: bool = True
    firefox_insecure: bool = False
    telegram_enabled: bool = False
    telegram_return_after_misses: int = 1
    telegram_disconnect_after_misses: int = 2
    firmware_checks_enabled: bool = False
    firmware_check_interval: int = 86400
    internet_checks_enabled: bool = False
    internet_check_interval: int = 60

    def validate(self):
        if type(self.internet_checks_enabled) is not bool or type(self.internet_check_interval) is not int or not 60 <= self.internet_check_interval <= 3600:
            raise ValueError("Internet checks must be boolean; interval must be 60–3600 seconds")
        if type(self.firmware_checks_enabled) is not bool or type(self.firmware_check_interval) is not int or not 86400 <= self.firmware_check_interval <= 604800:
            raise ValueError("Firmware checks must be boolean; interval must be 86400–604800 seconds")
        if type(self.telegram_enabled) is not bool or type(self.telegram_return_after_misses) is not int or not 1 <= self.telegram_return_after_misses <= 10:
            raise ValueError("Telegram enabled must be boolean; return threshold must be 1–10 samples")
        if type(self.telegram_disconnect_after_misses) is not int or not 1 <= self.telegram_disconnect_after_misses <= 10:
            raise ValueError("Telegram disconnect threshold must be 1–10 samples")
        if self.password_source not in {"file", "keychain"}:
            raise ValueError("Unknown credential source")
        if self.password_source == "keychain" and self.password:
            raise ValueError("Keychain mode requires an empty password field; no plaintext fallback")
        if type(self.firefox_insecure) is not bool or type(self.logs_newest_first) is not bool:
            raise ValueError("Browser TLS exception and log ordering must be TOML booleans")
        # NETGEAR's local hostname can resolve to public addresses even while the
        # connection reaches the router. DNS is never sufficient proof of identity.
        if self.router_host in ROUTER_HOSTNAMES:
            if self.tls_mode != "pinned":
                raise ValueError("Orbi hostname requires an independently verified certificate pin")
        else:
            addr = ipaddress.ip_address(self.router_host)
            if not addr.is_private or addr.is_loopback or addr.is_unspecified:
                raise ValueError("router_host must be a private LAN IP or a pinned Orbi hostname")
        if self.tls_mode not in {"system", "pinned", "insecure"}:
            raise ValueError("Invalid TLS mode")
        self.certificate_sha256 = self.certificate_sha256.replace(":", "").lower()
        if self.tls_mode == "pinned" and not re.fullmatch(r"[a-f0-9]{64}", self.certificate_sha256):
            raise ValueError("Pinned TLS requires a verified SHA-256 fingerprint")
        if self.soap_login not in {"v1", "v2"}:
            raise ValueError("Invalid SOAP login version")
        if self.devices_adapter not in {"basic", "extended"}:
            raise ValueError("Invalid attached-device adapter")
        if not set(self.enabled) <= {"info", "devices", "satellites", "wan", "uptime", "logs", "traffic", "config"}:
            raise ValueError("Unknown collection capability")
        if self.logs_adapter not in {"soap", "http", "firefox"}:
            raise ValueError("Invalid logs adapter")
        if self.router_timezone:
            ZoneInfo(self.router_timezone)
        if not 1 <= self.router_port <= 65535 or not 1 <= self.timeout <= 30:
            raise ValueError("Invalid port or timeout")
        if self.logs_interval < 60 or self.status_interval < 120 or self.config_interval < 3600:
            raise ValueError("Minimum intervals: logs 60s, status 120s, config 3600s")
        if not 1 <= self.retention_days <= 3650:
            raise ValueError("Invalid retention")
        return self


def load_settings(path: str | None = None, *, environment_overrides: bool = True) -> Settings:
    path = path or os.environ.get("ORBI_CONFIG", "config.local.toml")
    file = Path(path).expanduser()
    if not file.exists():
        return Settings(database=os.environ.get("ORBI_DATABASE", ".local/orbi.sqlite3") if environment_overrides else ".local/orbi.sqlite3").validate()
    if file.stat().st_mode & 0o077:
        raise ValueError("Local configuration permissions must be 0600 (chmod 600 config.local.toml)")
    values = tomllib.loads(file.read_text())
    if environment_overrides and "ORBI_DATABASE" in os.environ:
        values["database"] = os.environ["ORBI_DATABASE"]
    return Settings(**values).validate()
