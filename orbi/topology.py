"""Join reported connection-point MACs to node identities, never by IP or name."""
import time

from .parsing import optional_mac


def topology(store, interval, now=None):
    now = time.time() if now is None else now
    devices, info, satellites = (store.latest(kind) for kind in ("devices", "info", "satellites"))
    grace = interval * 2.5

    def fresh(observation):
        return bool(observation and 0 <= now - observation['at'] <= grace)

    def comparable(observation):
        return bool(devices and observation and
                    abs(devices['at'] - observation['at']) <= grace and
                    devices['firmware'] == observation['firmware'])

    router_mac = optional_mac(info['data'].get('router_mac')) if info else None
    router_identity = info
    router_basis = 'router_info'
    # On the reviewed RBR40 firmware, Hop=1 parents match the UI's "Orbi Router"
    # identity. A missing/conflicting parent or another firmware remains unknown.
    if not router_mac and info and satellites and info['data'].get('model') == 'RBR40' and satellites['firmware'] == 'V2.7.6.6':
        direct = [s for s in satellites['data']['satellites'] if s.get('hops') == 1]
        parents = {optional_mac(s.get('parent_mac')) for s in direct}
        satellite_macs = {s['mac'] for s in satellites['data']['satellites']}
        if len(parents) == 1 and None not in parents and not parents.intersection(satellite_macs):
            router_mac = parents.pop()
            router_identity = satellites
            router_basis = 'one_hop_satellite_parent'
    nodes = [{'id': 'router', 'kind': 'router', 'mac': router_mac, 'name': 'Orbi Router',
              'identity_observation_id': router_identity['id'] if router_identity else None,
              'identity_basis': router_basis,
              'stale': not (router_mac and fresh(info) and comparable(info) and fresh(router_identity) and comparable(router_identity)), 'devices': []}]
    for satellite in satellites['data']['satellites'] if satellites else []:
        nodes.append({'id': satellite['mac'], 'kind': 'satellite', 'mac': satellite['mac'],
                      'name': satellite.get('name') or 'Unnamed satellite',
                      'identity_observation_id': satellites['id'],
                      'stale': not (fresh(satellites) and comparable(satellites)), 'devices': []})
    by_mac = {}
    for node in nodes:
        if node['mac']:
            by_mac.setdefault(node['mac'], []).append(node)
    nicknames = dict(store.db.execute('SELECT mac,nickname FROM device_nicknames'))
    unassigned, associations = [], {}
    for device in devices['data']['devices'] if devices else []:
        parent = optional_mac(device.get('connected_orbi_mac'))
        candidates = by_mac.get(parent, [])
        node = candidates[0] if len(candidates) == 1 and not candidates[0]['stale'] else None
        client = {k: device.get(k) for k in ('mac', 'name', 'ip', 'connection')}
        client['nickname'] = nicknames.get(device['mac'])
        client['connected_orbi_mac'] = parent
        (node['devices'] if node else unassigned).append(client)
        associations[device['mac']] = {
            'node_id': node['id'] if node else None, 'node_name': node['name'] if node else None,
            'node_kind': node['kind'] if node else None, 'node_mac': parent,
            'state': 'stale' if not fresh(devices) else 'reported' if node else 'unknown',
            'observation_id': devices['id'], 'observed_at': devices['at'],
            'identity_observation_id': node['identity_observation_id'] if node else None,
        }
    for node in nodes:
        node['stale'] = bool(node['stale'] or not fresh(devices))
        node['devices'].sort(key=lambda d: (d['nickname'] or d['name'] or d['mac']).casefold())
        # An unknown assignment can belong to any node. Never present a partial count as a total.
        node['count'] = len(node['devices']) if not node['stale'] and not unassigned else None
    unassigned.sort(key=lambda d: (d['nickname'] or d['name'] or d['mac']).casefold())
    return {'nodes': nodes, 'unassigned': unassigned, 'associations': associations,
            'observation_id': devices['id'] if devices else None,
            'observed_at': devices['at'] if devices else None, 'stale': not fresh(devices),
            'complete': bool(fresh(devices) and not unassigned and all(not n['stale'] for n in nodes))}
