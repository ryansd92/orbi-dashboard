"""Keep DHCP address changes, not repetitive lease bookkeeping."""
from .event_labels import explain_event


def filter_fresh(records, leases, at):
    leases = {mac: dict(value) for mac, value in leases.items()}
    kept, counts = [], {'dhcp_baselines': 0, 'dhcp_renewals': 0}
    for record in records:
        detail = explain_event(record['message'])
        if detail['kind'] != 'dhcp_lease':
            kept.append({**record, 'kind': detail['kind']})
            continue
        mac, ip = detail['mac'], detail['ip']
        old = leases.get(mac)
        leases[mac] = {'ip': ip, 'seen_at': at, 'event_at': record.get('event_at')}
        if old is None:
            counts['dhcp_baselines'] += 1
        elif old['ip'] == ip:
            counts['dhcp_renewals'] += 1
        else:
            kept.append({**record, 'kind': 'dhcp_ip_changed', 'change': {
                'mac': mac, 'previous_ip': old['ip'], 'ip': ip,
                'previous_observed_at': old['seen_at'], 'previous_event_at': old.get('event_at'),
            }})
    # Bound baseline memory. Eviction causes a new baseline, never a false change.
    leases = dict(sorted(leases.items(), key=lambda item: item[1]['seen_at'], reverse=True)[:4096])
    return kept, leases, counts
