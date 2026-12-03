"""One origin, bounded HTTPS, no redirects; pin verified before sending credentials."""
import base64
import errno
import hashlib
import hmac
import http.client
import re
import ssl
import time
from xml.sax.saxutils import escape

from .parsing import CollectionError, soap_values
from .credentials import router_password

MAX_BODY = 2 * 1024 * 1024
NETWORK_ERRORS = {"connection_failed", "network_unreachable", "connection_refused", "connection_timeout"}
CONNECTION_HINTS = {
    "network_unreachable": "The process cannot reach the router. Check the address and macOS Local Network access for the app running this command.",
    "network_access_denied": "The operating system denied network access. Check app permissions and local network filtering.",
    "connection_refused": "The connection was refused. Confirm the HTTPS address and port shown in your working Firefox session.",
    "connection_timeout": "The router connection timed out. Confirm the address, port and local network access.",
    "connection_failed": "The router connection failed before a usable response was received.",
    "tls_failed": "TLS negotiation failed. No certificate-validation bypass has been enabled.",
    "certificate_pin_mismatch": "The router certificate differs from the saved pin. Verify its fingerprint in Firefox before changing the pin.",
}


def network_error_code(error):
    # Only fixed categories leave the transport; raw errors may contain sensitive data.
    if isinstance(error, TimeoutError) or error.errno == errno.ETIMEDOUT:
        return "connection_timeout"
    return {
        errno.EHOSTUNREACH: "network_unreachable",
        errno.ENETUNREACH: "network_unreachable",
        errno.ECONNREFUSED: "connection_refused",
        errno.EACCES: "network_access_denied",
        errno.EPERM: "network_access_denied",
    }.get(error.errno, "connection_failed")

# No arbitrary action API, config sessions, setters, QoS probes, or firmware checks.
OPERATIONS = {
    "info": ("DeviceInfo", "GetInfo"),
    "devices": ("DeviceInfo", "GetAttachDevice"),
    "devices_extended": ("DeviceInfo", "GetAttachDevice2"),
    "satellites": ("DeviceInfo", "GetAllSatellites"),
    "wan": ("WANIPConnection", "GetInfo"),
    "uptime": ("DeviceInfo", "GetSysUpTime"),
    "logs": ("DeviceInfo", "GetSystemLogs"),
    "traffic_enabled": ("DeviceConfig", "GetTrafficMeterEnabled"),
    "traffic": ("DeviceConfig", "GetTrafficMeterStatistics"),
    "config": ("LANConfigSecurity", "GetInfo"),
}


def readonly_page(path):
    # Only locally reviewed display pages; no CGI, query strings, encoded paths or actions.
    if not re.fullmatch(r"/[A-Za-z0-9_-]+\.html?", path):
        raise CollectionError("invalid_readonly_page")
    if re.search(r"reboot|reset|apply|update|upgrade|logout|clear|backup", path, re.I):
        raise CollectionError("unsafe_page")
    return path


class RouterTransport:
    def __init__(self, settings):
        self.settings = settings.validate()
        self.cookie = None
        self.last_request = 0.0
        self._password = None

    def password(self):
        if self._password is None:
            self._password = router_password(self.settings)
        return self._password

    def connection(self):
        s = self.settings
        context = ssl.create_default_context()
        if s.tls_mode in {"pinned", "insecure"}:
            # Scoped SSLContext, never a global SSL monkeypatch or environment switch.
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        conn = http.client.HTTPSConnection(s.router_host, s.router_port, timeout=s.timeout, context=context)
        try:
            conn.connect()
            if s.tls_mode == "pinned":
                actual = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
                if not hmac.compare_digest(actual, s.certificate_sha256):
                    raise CollectionError("certificate_pin_mismatch")
        except ssl.SSLError:
            conn.close()
            raise CollectionError("tls_failed") from None
        except OSError as error:
            conn.close()
            raise CollectionError(network_error_code(error)) from None
        except Exception:
            conn.close()
            raise
        return conn

    def request(self, method, path, body=None, headers=None):
        delay = max(0, 1 - (time.monotonic() - self.last_request))
        time.sleep(delay)
        self.last_request = time.monotonic()
        conn = None
        try:
            conn = self.connection()
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            status = response.status
            if status in {401, 403}:
                raise CollectionError("authentication_failed")
            if 300 <= status < 400:
                raise CollectionError("redirect_refused")
            if status == 404:
                raise CollectionError("endpoint_not_found")
            if status >= 400 and status != 500:
                raise CollectionError("http_error")
            # Overall read deadline as well as per-socket timeout prevents slow-drip hangs.
            deadline = time.monotonic() + self.settings.timeout
            chunks, length = [], 0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CollectionError("timeout")
                if conn.sock:
                    conn.sock.settimeout(remaining)
                chunk = response.read1(min(65536, MAX_BODY + 1 - length))
                if not chunk:
                    break
                chunks.append(chunk)
                length += len(chunk)
                if length > MAX_BODY:
                    raise CollectionError("response_too_large")
            from http.cookies import SimpleCookie
            cookies = SimpleCookie()
            for value in response.headers.get_all("Set-Cookie", []):
                cookies.load(value)
            if cookies:
                self.cookie = "; ".join(f"{k}={v.coded_value}" for k, v in cookies.items())
            return b"".join(chunks)
        except ssl.SSLError:
            raise CollectionError("tls_failed") from None
        except OSError as error:
            raise CollectionError(network_error_code(error)) from None
        except http.client.HTTPException:
            raise CollectionError("connection_failed") from None
        finally:
            if conn:
                conn.close()

    def _soap(self, service, action, params=None):
        allowed = set(OPERATIONS.values()) | {("DeviceConfig", "SOAPLogin"), ("ParentalControl", "Authenticate")}
        if (service, action) not in allowed:
            raise CollectionError("operation_not_allowlisted")
        urn = f"urn:NETGEAR-ROUTER:service:{service}:1"
        values = "".join(f"<{key}>{escape(value)}</{key}>" for key, value in (params or {}).items())
        action_xml = f'<m:{action} xmlns:m="{urn}">{values}</m:{action}>'
        if action == "Authenticate":
            action_xml = f"<Authenticate>{values}</Authenticate>"
        body = (f'<v:Envelope xmlns:v="http://schemas.xmlsoap.org/soap/envelope/">'
                f'<v:Header><SessionID>A7D88AE69687E58D9A00</SessionID></v:Header>'
                f'<v:Body>{action_xml}</v:Body></v:Envelope>')
        # Both reviewed clients use this legacy NETGEAR content type for XML SOAP.
        headers = {"SOAPAction": f"{urn}#{action}", "Content-Type": "multipart/form-data",
                   "User-Agent": "OrbiObserver/0.1", "Cache-Control": "no-cache"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        return soap_values(self.request("POST", "/soap/server_sa/", body.encode(), headers), action + "Response")

    def login(self):
        s = self.settings
        password = self.password()
        if s.soap_login == "v2":
            self._soap("DeviceConfig", "SOAPLogin", {"Username": s.username, "Password": password})
        else:
            self._soap("ParentalControl", "Authenticate", {"NewUsername": s.username, "NewPassword": password})

    def read(self, operation):
        if operation not in OPERATIONS:
            raise CollectionError("operation_not_allowlisted")
        return self._soap(*OPERATIONS[operation])

    def read_page(self, path):
        readonly_page(path)
        s = self.settings
        token = base64.b64encode(f"{s.username}:{self.password()}".encode()).decode()
        return self.request("GET", path, headers={"Authorization": f"Basic {token}"})
