"""Deterministic explanations; derived addresses remain in memory, not new indexes."""
import ipaddress
import re


def explain_event(message):
    lower = message.lower()
    result = {'kind': 'router', 'title': 'Router event', 'explanation': 'Orbi recorded an event we have not interpreted yet.',
              'mac': None, 'ip': None, 'routine': False}
    stamp = re.search(r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s*\w+\s+\d{1,2},\s*\d{4}\s+\d{2}:\d{2}:\d{2}', message)
    result['router_time'] = stamp[0] if stamp else None
    explicit_mac = re.search(r'\bMAC(?: address)?\s*:?\s*((?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2})\b', message, re.I)
    if explicit_mac:
        result['mac'] = explicit_mac[1].replace('-', ':').upper()
    dhcp = re.match(r'^\[DHCP IP:\s*([^\]]+)\]\s+to MAC address\s+([0-9a-f:-]{17})(?:,|\s|$)', message, re.I)
    if dhcp:
        try:
            ip = str(ipaddress.ip_address(dhcp[1].strip()))
            mac = dhcp[2].replace('-', ':').upper()
            if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', mac):
                raise ValueError()
        except ValueError:
            return result
        result.update(kind='dhcp_lease', title='IP address assigned or renewed', ip=ip, mac=mac, routine=True,
                      explanation='Orbi recorded a DHCP lease for this address. This can be an initial assignment or a renewal; it does not prove a new connection or an IP address change.')
    elif 'dos attack' in lower or 'port scan' in lower:
        result.update(kind='router_security_label', title='Traffic flagged by Orbi',
                      explanation='The router classified traffic as a possible scan or DoS attempt. This is not confirmation of an attack or compromise.')
    elif 'disconnect' in lower:
        result.update(kind='disconnect', title='Disconnection reported by Orbi',
                      explanation='The router recorded a disconnection. Check the original report for the affected connection; it may refer to the Internet link rather than a device.')
    elif 'admin' in lower or 'login' in lower:
        result.update(kind='admin_connection', title='Router administration access recorded',
                      explanation='Orbi recorded administration or login activity. The dashboard collector can generate these entries too; this does not by itself identify a person.')
    elif 'forward' in lower or 'trigger' in lower:
        result.update(kind='port_mapping', title='Port forwarding or triggering activity',
                      explanation='Orbi recorded activity associated with port forwarding or triggering. This entry alone does not establish a configuration change.')
    elif re.match(r'^\[Internet connected\]', message, re.I):
        result.update(kind='internet_connected', title='Internet connection reported available',
                      explanation='Orbi reported that its Internet connection was available. This is the router’s report, not an independent connectivity test.')
    return result
