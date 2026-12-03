"""Derive presence history from retained evidence, without inventing connection times."""
import json


def connection_history(db, mac, first_seen, start, end, interval, kind="devices"):
    if kind not in {"devices", "satellites"}:
        raise ValueError("Unknown inventory kind")
    # Bound work even for imported data with a much faster cadence. Keep the newest
    # evidence and explicitly mark the omitted part unknown.
    rows = db.execute("""SELECT id,at,source,firmware,data FROM observations
        WHERE kind=? AND at>=? AND at<=? AND json_extract(data,'$.complete')=1
        ORDER BY at DESC,id DESC LIMIT 6001""", (kind, start, end)).fetchall()
    truncated = len(rows) > 6000
    rows = list(reversed(rows[:6000]))
    if not truncated:
        previous = db.execute("""SELECT id,at,source,firmware,data FROM observations
            WHERE kind=? AND at<? AND json_extract(data,'$.complete')=1
            ORDER BY at DESC,id DESC LIMIT 1""", (kind, start)).fetchone()
        if previous:
            rows.insert(0, previous)
    samples = []
    for row in rows:
        data = json.loads(row['data'])
        if row['at'] < first_seen:
            continue
        sample = {'id': row['id'], 'at': row['at'], 'source': row['source'],
                  'firmware': row['firmware'], 'adapter': data.get('adapter'),
                  'listed': any(d['mac'] == mac for d in data[kind])}
        # For equal timestamps, the last observation is authoritative.
        if samples and samples[-1]['at'] == sample['at']:
            samples[-1] = sample
        else:
            samples.append(sample)
    grace = interval * 2.5
    segments, changes = [], []

    def segment(state, left, right, evidence=None):
        left, right = max(left, start), min(right, end)
        if right <= left:
            return
        if segments and segments[-1]['state'] == state and segments[-1]['end'] == left:
            segments[-1]['end'] = right
            segments[-1]['last_observation_id'] = evidence
        else:
            segments.append({'state': state, 'start': left, 'end': right,
                             'observation_id': evidence, 'last_observation_id': evidence})

    cursor = start
    previous = None
    for index, sample in enumerate(samples):
        at = sample['at']
        segment('unknown', cursor, at)
        next_at = samples[index+1]['at'] if index+1 < len(samples) else end
        until = min(next_at, at + grace, end)
        segment('listed' if sample['listed'] else 'not_listed', at, until, sample['id'])
        cursor = max(cursor, until)
        comparable = (previous is not None and at-previous['at'] <= grace
                      and sample['adapter'] == previous['adapter']
                      and sample['source'] == previous['source']
                      and sample['firmware'] == previous['firmware'])
        kind = None
        if at == first_seen and sample['listed']:
            kind = 'first_seen'
        elif previous is None:
            kind = 'baseline'
        elif not comparable:
            kind = 'resumed'
        elif sample['listed'] != previous['listed']:
            kind = 'appeared' if sample['listed'] else 'disappeared'
        if kind and start <= at <= end:
            changes.append({'kind': kind, 'at': at, 'listed': sample['listed'],
                            'observation_id': sample['id'], 'source': sample['source'],
                            'previous_observation_id': previous['id'] if previous else None,
                            'previous_at': previous['at'] if previous else None})
        previous = sample
    segment('unknown', cursor, end)
    return {'start': start, 'end': end, 'segments': segments, 'changes': changes[::-1],
            'arrivals': sum(c['kind'] == 'appeared' for c in changes),
            'departures': sum(c['kind'] == 'disappeared' for c in changes),
            'sample_count': sum(start <= s['at'] <= end for s in samples),
            'gap_after_seconds': grace, 'truncated': truncated}
