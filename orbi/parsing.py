"""Strict, allowlisted normalization. Router payloads never reach storage intact."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import html
import ipaddress
import re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
from .event_labels import explain_event


class CollectionError(Exception):
    """Only fixed, safe codes may be persisted or printed."""
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def safe_text(value, limit=160):
    text = " ".join(str(value or "").split())
    if re.search(r"password|passphrase|authorization|cookie|session.?id|secret|wpa.?key|wifi.?key", text, re.I):
        return "[sensitive text omitted]"
    return text[:limit]


def soap_values(payload: bytes, response: str) -> dict[str, str]:
    try:
        root = ET.fromstring(payload)
    except Exception:
        raise CollectionError("invalid_xml") from None
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    if any(True for _ in root.iter("Fault")):
        fault = next(root.iter("Fault"))
        # Only explicit Invalid Action is evidence of unsupported, not any fault.
        values = " ".join(n.text or "" for n in fault.iter())
        raise CollectionError("unsupported" if "Invalid Action" in values else "soap_fault")
    codes = [(n.text or "").strip() for n in root.iter("ResponseCode")]
    if any(c not in {"0", "000", "0000"} for c in codes):
        if any(c in {"401", "0001"} for c in codes):
            raise CollectionError("authentication_failed")
        raise CollectionError("soap_rejected")
    # Captured upstream auth replies can contain only ResponseCode, without a wrapper.
    if response in {"SOAPLoginResponse", "AuthenticateResponse"}:
        if not codes:
            raise CollectionError("authentication_unconfirmed")
        return {}
    nodes = list(root.iter(response))
    if not nodes:
        raise CollectionError("unexpected_schema")
    values = {n.tag: n.text or "" for n in nodes[0] if len(n) == 0}
    if response == "GetAttachDevice2Response":
        # This read returns a nested device list. It is normalized immediately;
        # unselected fields (including Upload/Download) never reach persistence.
        lists = list(nodes[0].findall("NewAttachDevice"))
        if len(lists) != 1:
            raise CollectionError("unexpected_schema")
        values["NewAttachDevice"] = ET.tostring(lists[0], encoding="unicode")
    if response == "GetAllSatellitesResponse":
        lists = list(nodes[0].findall("CurrentSatellites"))
        if len(lists) != 1:
            raise CollectionError("unexpected_satellite_schema")
        values["CurrentSatellites"] = ET.tostring(lists[0], encoding="unicode")
    return values


def field(values, *keys):
    for key in keys:
        value = values.get(key)
        if value and value.strip().lower() not in {"--", "unknown", "<unknown>"}:
            return safe_text(value)
    return None


def number(value):
    try:
        n = Decimal(str(value).replace(",", "").strip())
        return float(n) if n.is_finite() and n >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def mac_address(value):
    value = str(value).strip().replace("-", ":").upper()
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", value):
        raise CollectionError("invalid_device_mac")
    return value


def ip_address(value):
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def optional_mac(value):
    try:
        mac = mac_address(value)
    except CollectionError:
        return None
    # Missing, broadcast or multicast identifiers are not usable node identities.
    return None if mac == "00:00:00:00:00:00" or int(mac[:2], 16) & 1 else mac


def parse_devices(values):
    if "NewAttachDevice" not in values:
        raise CollectionError("unexpected_schema")
    text = html.unescape(values["NewAttachDevice"].strip())
    if text == "0":
        return {"devices": [], "complete": True}
    entries = text.split("@")
    if not entries[0].isdigit():
        raise CollectionError("unexpected_schema")
    declared = int(entries.pop(0))
    devices = []
    for entry in entries:
        if not entry.strip():
            continue
        parts = entry.split(";")
        if len(parts) < 4:
            raise CollectionError("incomplete_devices")
        mac = mac_address(parts[3])
        devices.append({"mac": mac, "ip": ip_address(parts[1]), "name": safe_text(parts[2]),
                        "connection": safe_text(parts[4]) if len(parts) > 4 else None,
                        "link_rate_mbps": number(parts[5]) if len(parts) > 5 else None,
                        "locally_administered_mac": bool(int(mac[:2], 16) & 2)})
    if declared > len(devices) or len({d['mac'] for d in devices}) != len(devices):
        raise CollectionError("incomplete_devices")
    if not devices and declared != 0:
        raise CollectionError("incomplete_devices")
    return {"devices": devices, "complete": True}


def parse_info(values):
    result = {"model": field(values, "ModelName", "NewModelName"),
              "firmware": field(values, "Firmwareversion", "FirmwareVersion", "NewFirmwareVersion")}
    if not any(result.values()):
        raise CollectionError("unexpected_schema")
    return result


def parse_devices_extended(values):
    try:
        root = ET.fromstring(values["NewAttachDevice"])
    except Exception:
        raise CollectionError("unexpected_schema") from None
    if root.tag != "NewAttachDevice" or (root.text or "").strip():
        raise CollectionError("unexpected_schema")
    devices = []
    def optional_bool(value):
        return {"true": True, "false": False, "1": True, "0": False}.get(str(value).strip().lower())
    for entry in root:
        if entry.tag != "Device":
            raise CollectionError("unexpected_schema")
        fields = {n.tag: n.text or "" for n in entry if not len(n)}
        if len(fields) != len(entry):
            raise CollectionError("unexpected_schema")
        mac = mac_address(fields.get("MAC", ""))
        devices.append({
            "mac": mac, "ip": ip_address(fields.get("IP", "")), "name": field(fields, "Name"),
            "connection": field(fields, "ConnectionType"), "link_rate_mbps": number(fields.get("Linkspeed")),
            "locally_administered_mac": bool(int(mac[:2], 16) & 2),
            "connected_orbi_mac": optional_mac(fields.get("ConnAPMAC")),
            "router_details": {
                "model": field(fields, "DeviceModel"), "type": field(fields, "DeviceTypeNameV2", "DeviceTypeName"),
                "brand": field(fields, "DeviceBrand"), "name_user_set": optional_bool(fields.get("NameUserSet")),
                "model_user_set": optional_bool(fields.get("DeviceModelUserSet")),
                "type_user_set": optional_bool(fields.get("DeviceTypeUserSet")),
            },
        })
    if len({d["mac"] for d in devices}) != len(devices):
        raise CollectionError("incomplete_devices")
    return {"devices": devices, "complete": True, "adapter": "GetAttachDevice2"}


def parse_satellites(values, router_model=None, router_firmware=None):
    """Normalize the reviewed GetAllSatellites response; never retain raw fields."""
    try:
        root = ET.fromstring(values["CurrentSatellites"])
    except Exception:
        raise CollectionError("unexpected_satellite_schema") from None
    if root.tag != "CurrentSatellites" or (root.text or "").strip() or len(root) > 64:
        raise CollectionError("unexpected_satellite_schema")
    satellites = []
    for entry in root:
        if entry.tag != "satellite" or (entry.text or "").strip() or (entry.tail or "").strip():
            raise CollectionError("unexpected_satellite_schema")
        fields = {n.tag: n.text or "" for n in entry if not len(n)}
        if len(fields) != len(entry):
            raise CollectionError("unexpected_satellite_schema")
        mac = mac_address(fields.get("MAC", ""))
        if mac == "00:00:00:00:00:00":
            raise CollectionError("incomplete_satellites")
        parent = fields.get("ParentMac", "").strip()
        try:
            parent = mac_address(parent) if parent else None
        except CollectionError:
            parent = None
        if parent == "00:00:00:00:00:00":
            parent = None
        code = field(fields, "BHConnStatus")
        signal = fields.get("SignalStrength", "").strip()
        hop = fields.get("Hop", "").strip()
        satellites.append({
            "mac": mac, "ip": ip_address(fields.get("IP", "")),
            "name": field(fields, "DeviceName"), "model": field(fields, "ModelName"),
            "firmware": field(fields, "FWVersion"), "connection": field(fields, "BHConnType"),
            "parent_mac": parent, "hops": int(hop) if re.fullmatch(r"\d{1,2}", hop) else None,
            # Only this code/firmware mapping has been compared with the admin UI.
            "backhaul_status": "good" if code == "2" and (router_model, router_firmware) == ("RBR40", "V2.7.6.6") else None,
            "backhaul_status_code": code,
            "signal_value": int(signal) if re.fullmatch(r"-?\d{1,3}", signal) else None,
            "signal_unit": None,
        })
    if len({s["mac"] for s in satellites}) != len(satellites):
        raise CollectionError("incomplete_satellites")
    return {"satellites": satellites, "complete": True, "adapter": "GetAllSatellites"}


def parse_uptime(values):
    value = field(values, "NewSysUpTime", "NewUptime", "SysUpTime")
    if value is None:
        raise CollectionError("unexpected_schema")
    match = re.fullmatch(r"(?:(\d+) days?[, ]+)?(\d+):(\d{2}):(\d{2})", value)
    if match:
        days, hours, minutes, seconds = [int(n or 0) for n in match.groups()]
        if minutes >= 60 or seconds >= 60:
            raise CollectionError("unexpected_schema")
        seconds = days * 86400 + hours * 3600 + minutes * 60 + seconds
    elif value.isdigit():
        seconds = int(value)
    else:
        raise CollectionError("unexpected_schema")
    return {"uptime_seconds": seconds}


def parse_wan(values):
    state = field(values, "NewConnectionStatus", "ConnectionStatus")
    if state is None:
        raise CollectionError("unexpected_schema")
    if state.lower() not in {"connected", "disconnected", "connecting", "disconnecting"}:
        raise CollectionError("unexpected_schema")
    return {"wan_status": state.lower()}


CONFIG_FIELDS = {"NewLANIP": "lan_ip", "NewLANSubnet": "lan_subnet", "NewDHCPEnabled": "dhcp_enabled"}


def parse_config(values):
    result = {}
    for key, name in CONFIG_FIELDS.items():
        if key in values:
            value = values[key]
            if name == "dhcp_enabled":
                if value.lower() not in {"0", "1", "true", "false"}:
                    raise CollectionError("unexpected_schema")
                result[name] = value.lower() in {"1", "true"}
            else:
                result[name] = ip_address(value)
                if result[name] is None:
                    raise CollectionError("unexpected_schema")
    if not result:
        raise CollectionError("unexpected_schema")
    return result


def config_diff(before, after):
    # Missing fields mean unknown, never a deletion. Explicit [] means mappings removed.
    allowed = set(CONFIG_FIELDS.values()) | {"port_mappings", "firmware"}
    return [{"field": key, "before": before[key], "after": after[key]}
            for key in sorted(before.keys() & after.keys() & allowed) if before[key] != after[key]]


def parse_traffic(values):
    result = {}
    for key, name in [("NewTodayUpload", "today_upload"), ("NewTodayDownload", "today_download"),
                      ("NewMonthUpload", "month_upload"), ("NewMonthDownload", "month_download")]:
        result[name] = number(values.get(key, "").split("/")[0])
    if all(v is None for v in result.values()):
        raise CollectionError("unexpected_schema")
    # Deliberately retain router units; don't assume decimal/binary MB before UI comparison.
    return {"totals": result, "unit": "router-reported units (unverified)", "throughput": None}


def extract_log_html(payload, selector="textarea"):
    soup = BeautifulSoup(payload, "html.parser")
    nodes = soup.select(selector)
    if len(nodes) != 1:
        raise CollectionError("log_selector_mismatch")
    return nodes[0].get_text("\n")


def parse_logs(text, zone="", newest_first=True):
    records = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Reject login pages/HTML; do not interpret failed authentication as empty logs.
        if not re.match(r"\[[^\]]{1,120}\]", line):
            raise CollectionError("unexpected_log_schema")
        message = safe_text(line, 600)
        kind = explain_event(message)['kind']
        timestamp = None
        match = re.search(r"((?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s*\w+\s+\d{1,2},\s*\d{4}\s+\d{2}:\d{2}:\d{2})", line)
        quality = "timezone_unknown" if not zone else "unparsed"
        if match and zone:
            try:
                naive = datetime.strptime(match[1], "%A, %B %d, %Y %H:%M:%S")
                local = naive.replace(tzinfo=ZoneInfo(zone))
                # Ambiguous or nonexistent DST time must not become a confident instant.
                if local.utcoffset() != local.replace(fold=1).utcoffset():
                    quality = "dst_ambiguous"
                else:
                    timestamp = local.astimezone(timezone.utc).isoformat()
                    quality = "router_local_time"
            except ValueError:
                pass
        records.append({"message": message, "kind": kind, "event_at": timestamp, "time_quality": quality})
    return list(reversed(records)) if newest_first else records


def log_overlap(previous, current):
    """Oldest-first ordered overlap preserves multiplicity within snapshots."""
    # Classification changes must not turn an overlapping snapshot into new events.
    def identity(row):
        return {k: v for k, v in row.items() if k != 'kind'} if isinstance(row, dict) else row
    previous_keys = [identity(row) for row in previous]
    current_keys = [identity(row) for row in current]
    for size in range(min(len(previous), len(current)), 0, -1):
        if previous_keys[-size:] == current_keys[:size]:
            return current[size:], "identical_snapshot_ambiguous" if previous_keys == current_keys else "overlap"
    return current, "no_overlap_possible_gap" if previous else "initial"


def counter_rate(previous, current, max_gap=360, bits=None, max_bps=1_000_000_000):
    """Only explicit cumulative WAN byte counters; never link rates or meter totals."""
    if not previous:
        return {"bps": None, "reason": "first_sample"}
    elapsed = current["at"] - previous["at"]
    if elapsed <= 0 or elapsed > max_gap:
        return {"bps": None, "reason": "sample_gap"}
    if current.get("epoch") is None or current.get("epoch") != previous.get("epoch"):
        return {"bps": None, "reason": "unknown_or_changed_epoch"}
    if current.get("bytes") is None or previous.get("bytes") is None:
        return {"bps": None, "reason": "missing_counter"}
    delta = current["bytes"] - previous["bytes"]
    if delta < 0:
        # Wrap only with a confirmed width and values near the boundaries.
        if bits and previous["bytes"] > 0.9 * 2**bits and current["bytes"] < 0.1 * 2**bits:
            delta += 2**bits
        else:
            return {"bps": None, "reason": "counter_reset"}
    rate = delta * 8 / elapsed
    if rate < 0 or rate > max_bps:
        return {"bps": None, "reason": "implausible_delta"}
    return {"bps": rate, "reason": "valid"}
