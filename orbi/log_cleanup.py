"""Explicit local cleanup of historical DHCP noise; no router access."""
import json

from .log_policy import filter_fresh


def cleanup_dhcp(store):
    store.prepare_log_encryption()
    checkpoint = store.read_log_checkpoint()
    latest = store.latest('logs')
    leases, removed, changes = {}, 0, 0
    previous_epoch, previous_observation = None, None
    # Called under the collector lock. One atomic transaction preserves evidence
    # and the checkpoint together, or rolls everything back on decryption failure.
    with store.db:
        rows = store.db.execute('SELECT * FROM events ORDER BY observed_at,id').fetchall()
        for row in rows:
            event = store.decode(row)
            if event['observation_id'] != previous_observation:
                observation = store.decode(store.db.execute('SELECT * FROM observations WHERE id=?', (event['observation_id'],)).fetchone())
                epoch = observation['data'].get('epoch')
                if epoch != previous_epoch:
                    leases = {}
                previous_epoch, previous_observation = epoch, event['observation_id']
            record = {k: event[k] for k in ('message', 'kind', 'event_at', 'time_quality')}
            if event.get('change') and event['kind'] == 'dhcp_ip_changed':
                change = event['change']
                leases[change['mac']] = {'ip': change['ip'], 'seen_at': event['observed_at'], 'event_at': event['event_at']}
                changes += 1
                continue
            kept, leases, _ = filter_fresh([record], leases, event['observed_at'])
            if not kept:
                store.db.execute('DELETE FROM events WHERE id=?', (event['id'],))
                removed += 1
            else:
                updated = kept[0]
                if updated['kind'] == 'dhcp_ip_changed':
                    changes += 1
                    store.db.execute('UPDATE events SET kind=?,message=? WHERE id=?',
                                     (updated['kind'], store.encode_event(updated, event['id']), event['id']))
                elif updated['kind'] != event['kind']:
                    store.db.execute('UPDATE events SET kind=? WHERE id=?', (updated['kind'], event['id']))
        # Remove DHCP noise and repeated raw buffers from every encrypted snapshot,
        # retaining only the records that actually support surviving event rows.
        snapshots = store.db.execute("SELECT * FROM observations WHERE kind='logs' ORDER BY id").fetchall()
        for row in snapshots:
            obs = store.decode(row)
            events = [store.decode(e) for e in store.db.execute('SELECT * FROM events WHERE observation_id=? ORDER BY snapshot_position,id', (obs['id'],))]
            records = [{k: e[k] for k in ('message', 'kind', 'event_at', 'time_quality', 'change') if k in e} for e in events]
            data = {**obs['data'], 'records': records, 'new_events': len(records),
                    'retention_policy': 'changes-v1', 'historical_cleanup': True}
            value = json.dumps(data) if store.demo else json.dumps({'encrypted_log': store.log_cipher.encrypt(data, store.log_context('observation', obs['id']))})
            store.db.execute('UPDATE observations SET data=? WHERE id=?', (value, obs['id']))
            for index, e in enumerate(events):
                store.db.execute('UPDATE events SET snapshot_position=? WHERE id=?', (index, e['id']))
        if latest and latest['data'].get('epoch') != previous_epoch:
            leases = {}
        if checkpoint is None and latest:
            checkpoint = {'fingerprints': store.log_fingerprints(latest['data']['records']),
                          'leases': leases, 'epoch': latest['data'].get('epoch')}
        elif checkpoint:
            # A newer filtering checkpoint may contain suppressed baselines that
            # were never events; preserve those instead of forgetting devices.
            checkpoint = {**checkpoint, 'leases': {**leases, **checkpoint['leases']}}
        if checkpoint:
            store.write_log_checkpoint(checkpoint)
    return {'removed': removed, 'ip_changes': changes, 'snapshots_rewritten': len(snapshots)}
