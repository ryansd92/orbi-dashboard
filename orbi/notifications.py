"""Durable device alerts. All calls run in the single scheduled collector."""
import hashlib
import json
import math
import time
from datetime import datetime, timezone

from .parsing import CollectionError


def meta(store, key, default=None):
    row = store.db.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(store, key, value):
    store.db.execute('INSERT INTO metadata VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, json.dumps(value)))


def observe_devices(store, observation, previous, data, source, firmware, at):
    """Called inside ingest's transaction, before updating inventory presence."""
    destination = store.notification_destination
    if not destination or store.demo:
        return
    checkpoint = meta(store, 'telegram_checkpoint')
    uptime = store.latest('uptime')
    epoch = uptime['data'].get('epoch') if uptime else None
    baseline = not checkpoint or checkpoint['destination'] != destination
    comparable = (not baseline and previous and previous['id'] == checkpoint['observation_id']
                  and 0 <= at-previous['at'] <= store.notification_interval * 2.5
                  and previous['source'] == source and previous['firmware'] == firmware
                  and previous['data'].get('adapter') == data.get('adapter')
                  and checkpoint.get('uptime_epoch') == epoch)
    known = {row['mac'] for row in store.db.execute('SELECT mac FROM devices')}
    absent = {row['mac']: row['absent_samples'] for row in store.db.execute('SELECT * FROM notification_devices')}
    current = {device['mac']: device for device in data['devices']}
    previous_macs = {d['mac'] for d in previous['data']['devices']} if previous else set()
    sessions = {row['mac']: dict(row) for row in store.db.execute('SELECT * FROM notification_sessions')}
    if not comparable:
        store.db.execute('DELETE FROM notification_devices')
        absent = {}
        sessions = {}

    def enqueue(mac, kind, prior=None, details=None):
        store.db.execute('''INSERT OR IGNORE INTO notification_outbox
            (observation_id,previous_observation_id,mac,kind,created_at,destination,details)
            VALUES(?,?,?,?,?,?,?)''', (observation, prior, mac, kind, at, destination,
                                     json.dumps(details, allow_nan=False) if details else None))

    for mac in current:
        kind = None
        if not baseline and mac not in known:
            kind = 'new_device'
        elif comparable and absent.get(mac, 0) >= store.notification_return_after_misses:
            kind = 'returned_device'
        if kind:
            enqueue(mac, kind, previous['id'] if previous else None)
    # An observation gap is unknown, not an absence. Start counting afresh.
    for mac in sorted(known | current.keys()):
        misses = 0 if mac in current else min(10, absent.get(mac, 0) + 1)
        store.db.execute('''INSERT INTO notification_devices VALUES(?,?)
            ON CONFLICT(mac) DO UPDATE SET absent_samples=excluded.absent_samples''', (mac, misses))
        session = sessions.get(mac)
        if mac in current:
            # On upgrade, baseline, a gap or a changed source, the original start
            # is unknown. Never substitute the inventory's all-time first_seen.
            if not session or absent.get(mac, 0):
                session = {'mac': mac, 'started_at': at,
                           'start_after': previous['at'] if comparable and mac not in previous_macs else None,
                           'start_observation_id': observation, 'first_absent_at': None,
                           'first_absent_observation_id': None, 'departure_alerted': 0}
            session.update(last_present_at=at, last_present_observation_id=observation,
                           device=json.dumps({k: current[mac].get(k) for k in ('name', 'ip')}))
        elif session:
            if session['first_absent_at'] is None:
                session['first_absent_at'] = at
                session['first_absent_observation_id'] = observation
            if misses >= store.notification_disconnect_after_misses and not session['departure_alerted']:
                details = {
                    'device': json.loads(session['device']),
                    'first_seen_at': session['started_at'], 'last_seen_at': session['last_present_at'],
                    'start_after': session['start_after'],
                    'first_absent_at': session['first_absent_at'], 'confirmed_at': at,
                    'duration_min_seconds': max(0, session['last_present_at'] - session['started_at']),
                    'duration_max_seconds': max(0, session['first_absent_at'] - session['start_after']) if session['start_after'] is not None else None,
                    'start_observation_id': session['start_observation_id'],
                    'first_absent_observation_id': session['first_absent_observation_id'],
                    'absent_samples': misses,
                }
                enqueue(mac, 'disconnected_device', session['last_present_observation_id'], details)
                session['departure_alerted'] = 1
        if session:
            store.db.execute('''INSERT INTO notification_sessions
                (mac,started_at,start_after,start_observation_id,last_present_at,last_present_observation_id,
                 first_absent_at,first_absent_observation_id,departure_alerted,device)
                VALUES(:mac,:started_at,:start_after,:start_observation_id,:last_present_at,:last_present_observation_id,
                       :first_absent_at,:first_absent_observation_id,:departure_alerted,:device)
                ON CONFLICT(mac) DO UPDATE SET started_at=excluded.started_at,start_after=excluded.start_after,
                start_observation_id=excluded.start_observation_id,last_present_at=excluded.last_present_at,
                last_present_observation_id=excluded.last_present_observation_id,first_absent_at=excluded.first_absent_at,
                first_absent_observation_id=excluded.first_absent_observation_id,
                departure_alerted=excluded.departure_alerted,device=excluded.device''', session)
    put(store, 'telegram_checkpoint', {'destination': destination, 'observation_id': observation, 'uptime_epoch': epoch})


def clean(value, limit=100):
    return ''.join(c for c in str(value or '') if c.isprintable())[:limit]


def duration(seconds):
    seconds = max(0, int(seconds))
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return ' '.join(f'{value}{unit}' for value, unit in [(days, 'd'), (hours, 'h'), (minutes, 'm'), (seconds, 's')] if value) or '0s'


def timestamp(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')


def message(store, row):
    departure = row['kind'] == 'disconnected_device'
    if departure:
        details = json.loads(row['details'])
        device = details['device']
    else:
        observation = store.decode(store.db.execute('SELECT * FROM observations WHERE id=?', (row['observation_id'],)).fetchone())
        device = next(d for d in observation['data']['devices'] if d['mac'] == row['mac'])
    nickname = store.db.execute('SELECT nickname FROM device_nicknames WHERE mac=?', (row['mac'],)).fetchone()
    title = 'Device disconnected (Orbi report)' if departure else 'New device observed' if row['kind'] == 'new_device' else 'Device returned to Orbi’s list'
    name = clean(nickname[0] if nickname else device.get('name')) or 'Unnamed device'
    at = timestamp(row['created_at'])
    if departure:
        minimum, maximum = details['duration_min_seconds'], details['duration_max_seconds']
        if maximum is not None:
            estimate = f"Estimated connected duration: {duration(math.floor(minimum))}–{duration(math.ceil(maximum))}"
        elif minimum > 0:
            estimate = f"Observed for at least {duration(math.floor(minimum))}; connection start unknown."
        else:
            estimate = 'Connected duration unknown: only one sighting; connection start unknown.'
        return (f'Orbi Observer — {title}\n{name}\n'
                f"Last IP: {clean(device.get('ip')) or 'unknown'} · MAC: {row['mac']}\n"
                f"{estimate}\nLast seen: {timestamp(details['last_seen_at'])}\n"
                f"First missing: {timestamp(details['first_absent_at'])}\n"
                f"Confirmed after {details['absent_samples']} successful absent polls: {at}\n"
                f"Alert #{row['id']} · Absence observation #{row['observation_id']}"
                + (f" · Last presence #{row['previous_observation_id']}" if row['previous_observation_id'] else '')
                + '\nBased on periodic Orbi listings, not an independent connectivity test. Brief changes between polls may be missed.')
    return (f'Orbi Observer — {title}\n{name}\n'
            f"IP: {clean(device.get('ip')) or 'unknown'} · MAC: {row['mac']}\n"
            f"Observed: {at}\nAlert #{row['id']} · Observation #{row['observation_id']}\n"
            'Reported by the router; not proof of an exact connection time or a security problem.')


class Notifier:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings
        self.client = None
        self.destination = None
        store.notification_destination = None
        if store.demo or not settings.telegram_enabled:
            # Prevent replay if notification collection was deliberately disabled.
            with store.db:
                store.db.execute("DELETE FROM metadata WHERE key='telegram_checkpoint'")
                store.db.execute("UPDATE notification_outbox SET status='cancelled',error='notifications_disabled' WHERE status='pending'")
            return
        from .telegram import TelegramClient, load_credentials
        try:
            token, chat = load_credentials(settings)
            self.client = TelegramClient(token, chat)
            self.destination = hashlib.sha256(f'{token.split(":")[0]}:{chat}'.encode()).hexdigest()
            store.notification_destination = self.destination
            store.notification_interval = settings.status_interval
            store.notification_return_after_misses = settings.telegram_return_after_misses
            store.notification_disconnect_after_misses = settings.telegram_disconnect_after_misses
        except CollectionError as error:
            with store.db:
                put(store, 'telegram_health', {'error': error.code, 'at': time.time()})

    def flush(self, now=None):
        if not self.client or self.store.demo:
            return
        now = time.time() if now is None else now
        store = self.store
        with store.db:
            store.db.execute("UPDATE notification_outbox SET status='cancelled',error='destination_changed' WHERE status='pending' AND destination<>?", (self.destination,))
            store.db.execute("UPDATE notification_outbox SET status='expired',error='delivery_window_expired' WHERE status='pending' AND created_at<?", (now-86400,))
        if now < meta(store, 'telegram_next_attempt_at', 0):
            return
        row = store.db.execute("SELECT * FROM notification_outbox WHERE status='pending' AND next_attempt_at<=? ORDER BY id LIMIT 1", (now,)).fetchone()
        if not row:
            return
        attempts = row['attempts'] + 1
        error, delay = None, 0
        try:
            self.client.send(message(store, row))
        except CollectionError as exc:
            error = exc.code
            delay = max(min(21600, 60 * 2**min(attempts-1, 9)), getattr(exc, 'retry_after', 0))
            if error in {'telegram_unauthorized', 'telegram_forbidden'}:
                delay = max(delay, 21600)
        except Exception:
            error, delay = 'telegram_delivery_failed', 60 * 2**min(attempts-1, 8)
        with store.db:
            status = 'sent' if not error else 'failed' if attempts >= 10 else 'pending'
            store.db.execute('UPDATE notification_outbox SET status=?,attempts=?,next_attempt_at=?,sent_at=?,error=? WHERE id=?',
                             (status, attempts, now+delay, now if not error else None, error, row['id']))
            put(store, 'telegram_next_attempt_at', now + max(5, delay))
            put(store, 'telegram_health', {'at': now, 'error': error, 'last_alert_id': row['id']})


def notification_health(store, enabled):
    return {'enabled': bool(enabled and not store.demo),
            'counts': {r['status']: r['count'] for r in store.db.execute('SELECT status,count(*) AS count FROM notification_outbox GROUP BY status')},
            'delivery': meta(store, 'telegram_health'),
            'next_attempt_at': meta(store, 'telegram_next_attempt_at', 0)}
