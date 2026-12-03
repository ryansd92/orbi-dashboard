"""Read the public download-center catalog. Never contacts or updates a router."""
import http.client
import json
import re
import ssl
import time

from .parsing import CollectionError

MODELS = frozenset({'RBR40', 'RBW30'})
HOST = 'www.netgear.com'
PATH = '/support/webruntime/api/apex/execute?language=en-US&asGuest=true&htmlEncode=false'
MAX_BYTES = 1_000_000


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r'[Vv]?\d{1,5}(?:\.\d{1,5}){3}', value):
        return None
    return tuple(int(n) for n in value.lstrip('Vv').split('.'))


def parse_catalog(model, payload):
    """Strictly interpret the page's latest flag, never the highest historical ZIP."""
    try:
        if model not in MODELS:
            raise ValueError()
        data = json.loads(payload['returnValue'])
        asset = data['productAsset']
        if data['meta']['code'] != 200 or asset['product'] != model or type(asset['EOLStatus']) is not bool:
            raise ValueError()
        latest = [d for d in data['Downloads'] if d['DownloadType'] == 'Firmware' and d['LatestVersion'] is True]
        if len(latest) != 1:
            raise ValueError()
        item = latest[0]
        match = re.fullmatch(re.escape(model) + r' Firmware Version (\d{1,5}(?:\.\d{1,5}){3})', item['Title'])
        if not match or item['Language'] != 'en_US':
            raise ValueError()
        notes = item.get('ReleaseNotesKB')
        # Only retain reviewed official links. No remote HTML or download URLs.
        if not isinstance(notes, str) or not re.fullmatch(r'https://kb\.netgear\.com/\d+/?', notes):
            notes = None
        return {'model': model, 'latest_version': 'V' + match[1],
                'support_status': 'end_of_service' if asset['EOLStatus'] else 'not_marked_eos',
                'source_url': f'https://www.netgear.com/support/product/{model.lower()}',
                'release_notes_url': notes,
                'adapter': 'netgear-public-download-center-v1'}
    except (KeyError, TypeError, ValueError):
        raise CollectionError('catalog_schema_changed') from None


def fetch_catalog(model):
    if model not in MODELS:
        raise CollectionError('catalog_model_unreviewed')
    # Observed on the public product page on 2026-12-02. This is a guest,
    # read-only website method, NOT a router SOAP method. A changed Salesforce
    # class identifier must fail closed and be reviewed, never guessed/scanned.
    request = {'namespace': '', 'classname': '@udd/01pQU000002YDx1',
               'method': 'getProductDetailSection', 'isContinuation': False,
               'params': {'productName': model.lower(), 'selectedLanguage': 'en_US'}, 'cacheable': False}
    connection = http.client.HTTPSConnection(HOST, timeout=8, context=ssl.create_default_context())
    deadline = time.monotonic() + 16
    try:
        connection.request('POST', PATH, json.dumps(request),
                           {'Content-Type': 'application/json', 'Accept': 'application/json',
                            'User-Agent': 'OrbiObserver/0.1 firmware-catalog'})
        response = connection.getresponse()
        if response.status != 200:
            raise CollectionError('catalog_http_error')  # Includes redirects; never follows them.
        chunks, size = [], 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CollectionError('catalog_timeout')
            if connection.sock:
                connection.sock.settimeout(min(8, remaining))
            chunk = response.read1(min(65536, MAX_BYTES + 1 - size))
            size += len(chunk)
            if size > MAX_BYTES:
                raise CollectionError('catalog_response_too_large')
            if not chunk:
                break
            chunks.append(chunk)
        try:
            return parse_catalog(model, json.loads(b''.join(chunks)))
        except (ValueError, UnicodeError):
            raise CollectionError('catalog_schema_changed') from None
    except ssl.SSLError:
        raise CollectionError('catalog_tls_failed') from None
    except (OSError, http.client.HTTPException):
        raise CollectionError('catalog_connection_failed') from None
    finally:
        connection.close()


def nodes(store, interval, now):
    result = []
    info = store.latest('info')
    if info:
        result.append({'id': 'router', 'name': 'Orbi Router', 'kind': 'router',
                       'model': info['data'].get('model'), 'installed_version': info['data'].get('firmware'),
                       'observed_at': info['at'], 'observation_id': info['id'],
                       'installed_stale': not 0 <= now - info['at'] <= 2.5 * interval})
    for row in store.db.execute('SELECT * FROM satellites ORDER BY mac'):
        data = json.loads(row['data'])
        result.append({'id': row['mac'], 'name': data.get('name') or 'Orbi Satellite', 'kind': 'satellite',
                       'model': data.get('model'), 'installed_version': data.get('firmware'),
                       'observed_at': row['last_seen'], 'observation_id': row['observation_id'],
                       'installed_stale': not row['present'] or not 0 <= now - row['last_seen'] <= 2.5 * interval})
    return result


def check_due(store, settings, *, fetch=fetch_catalog, now=None):
    """One public request per tick; persists scheduling across restarts/failures."""
    if store.demo or not settings.firmware_checks_enabled:
        return False
    now = time.time() if now is None else now
    models = sorted({n['model'] for n in nodes(store, settings.status_interval, now) if n['model'] in MODELS})
    for model in models:
        row = store.db.execute('SELECT * FROM firmware_catalog WHERE model=?', (model,)).fetchone()
        if row and row['next_attempt_at'] > now:
            continue
        failures = (row['failures'] if row else 0) + 1
        retry = now + min(86400, 3600 * 2 ** min(failures - 1, 5))
        # Reserve before network I/O, including recovery from process termination.
        with store.db:
            store.db.execute('''INSERT INTO firmware_catalog(model,attempted_at,next_attempt_at,failures,error)
                VALUES(?,?,?,?,?) ON CONFLICT(model) DO UPDATE SET attempted_at=excluded.attempted_at,
                next_attempt_at=excluded.next_attempt_at,failures=excluded.failures,error=excluded.error''',
                (model, now, retry, failures, 'catalog_check_interrupted'))
        try:
            data = fetch(model)
            with store.db:
                obs = store.add_observation('firmware_catalog_' + model, data, 'netgear_public_catalog', now)
                store.db.execute('''UPDATE firmware_catalog SET data=?,checked_at=?,next_attempt_at=?,
                    failures=0,error=NULL,observation_id=? WHERE model=?''',
                    (json.dumps(data), now, now + settings.firmware_check_interval, obs, model))
        except Exception as exc:
            # Never persist exception text or public response bodies.
            error = exc.code if isinstance(exc, CollectionError) and exc.code.startswith('catalog_') else 'catalog_check_failed'
            with store.db:
                store.db.execute('UPDATE firmware_catalog SET error=? WHERE model=?', (error, model))
        return True
    return False


def firmware_status(store, settings, now=None):
    now = time.time() if now is None else now
    enabled = settings.firmware_checks_enabled or store.demo
    items = nodes(store, settings.status_interval, now)
    for node in items:
        row = store.db.execute('SELECT * FROM firmware_catalog WHERE model=?', (node['model'],)).fetchone()
        catalog = dict(row) if row else None
        if catalog:
            catalog['data'] = json.loads(catalog['data']) if catalog['data'] else None
        fresh = bool(enabled and catalog and catalog['checked_at'] is not None and not catalog['error']
                     and 0 <= now - catalog['checked_at'] <= settings.firmware_check_interval * 2)
        node.update(catalog=catalog, catalog_stale=not fresh, comparison='unknown', reason=None)
        if not enabled:
            node['reason'] = 'Checks disabled'
        elif node['model'] not in MODELS:
            node['reason'] = 'Model not yet supported by this checker'
        elif not fresh:
            node['reason'] = 'Published version not verified recently'
        elif node['installed_stale']:
            node['reason'] = 'Installed version observation is stale or node is absent'
        else:
            installed, published = version(node['installed_version']), version(catalog['data']['latest_version'])
            if installed is None or published is None:
                node['reason'] = 'Version format not recognized'
            else:
                node['comparison'] = 'matches_latest' if installed == published else 'update_available' if installed < published else 'newer_than_listed'
    return {'enabled': enabled, 'mode': 'demo' if store.demo else 'live',
            'interval': settings.firmware_check_interval, 'items': items}
