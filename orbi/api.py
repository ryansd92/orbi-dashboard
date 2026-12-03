import os
from pathlib import Path
import time

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import load_settings
from .store import Store, decode
from .history import connection_history
from .parsing import CollectionError
from .event_labels import explain_event
from .topology import topology


class NicknameUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nickname: str = Field(max_length=80)

    @field_validator("nickname")
    @classmethod
    def normalize(cls, value):
        if any(not char.isprintable() for char in value):
            raise ValueError("Use a single line of printable text")
        return value.strip()


DEVICE_SELECT = """SELECT d.*,n.nickname,
    r.model AS device_model,r.type AS device_type,r.brand AS device_brand,
    r.name_user_set,r.model_user_set,r.type_user_set,
    r.observed_at AS details_observed_at,r.observation_id AS details_observation_id
    FROM devices d LEFT JOIN device_nicknames n ON n.mac=d.mac
    LEFT JOIN device_details r ON r.mac=d.mac"""


def create_app(settings=None, demo=None):
    settings = settings or load_settings()
    demo = os.environ.get("ORBI_DEMO") == "1" if demo is None else demo
    app = FastAPI(title="Orbi Observer", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])

    @app.exception_handler(CollectionError)
    async def collection_error(request, error):
        return JSONResponse({'detail': error.code}, status_code=503)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        from urllib.parse import urlsplit
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).hostname not in {"localhost", "127.0.0.1", "::1"}:
            return JSONResponse({"detail": "Local origins only"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'"
        return response

    def store():
        return Store(settings.database, demo=demo)

    def query(sql, params=()):
        s = store()
        try:
            return [s.decode(row) for row in s.db.execute(sql, params).fetchall()]
        finally:
            s.close()

    def latest(kind):
        s = store()
        try:
            return s.latest(kind)
        finally:
            s.close()

    def stale(obs, interval):
        return not obs or time.time() - obs["at"] > interval * 2.5

    @app.get("/api/overview")
    def overview():
        from .internet import status as internet_status
        snapshots = {k: latest(k) for k in ["info", "devices", "wan", "uptime", "traffic", "reachability"]}
        devices = snapshots["devices"]
        return {"mode": "demo" if demo else "live", "now": time.time(), "router_address": settings.router_host,
                "expected_model": "RBR40", "expected_firmware": "V2.7.6.6", "snapshots": snapshots,
                "internet": internet_status(latest("internet"), settings, demo=demo),
                "device_count": len(devices["data"]["devices"]) if devices else None,
                "stale": {k: stale(v, settings.config_interval if k == "traffic" else settings.status_interval) for k, v in snapshots.items()},
                "findings": query("SELECT * FROM findings ORDER BY at DESC,id DESC LIMIT 8")}

    @app.get("/api/devices")
    def devices():
        return {"items": query(DEVICE_SELECT + " ORDER BY present DESC,last_seen DESC,COALESCE(n.nickname,d.name)"),
                "observation": latest("devices"), "stale": stale(latest("devices"), settings.status_interval)}

    @app.get("/api/firmware")
    def firmware():
        from .firmware import firmware_status
        s = store()
        try:
            s.db.execute("BEGIN")
            return firmware_status(s, settings)
        finally:
            s.close()

    @app.get("/api/topology")
    def device_topology():
        s = store()
        try:
            # One SQLite read snapshot keeps node identities, clients and nicknames coherent.
            s.db.execute("BEGIN")
            return topology(s, settings.status_interval)
        finally:
            s.close()

    @app.put("/api/devices/{mac}/nickname")
    def set_nickname(mac: str, update: NicknameUpdate, request: Request):
        # A non-simple header prevents cross-site form/fetch writes; no CORS is enabled.
        if request.headers.get("x-orbi-local") != "1":
            raise HTTPException(403, "Local dashboard write header required")
        mac = mac.upper()
        s = store()
        try:
            with s.db:
                if not s.db.execute("SELECT 1 FROM devices WHERE mac=?", (mac,)).fetchone():
                    raise HTTPException(404, "Device not found")
                if update.nickname:
                    s.db.execute("""INSERT INTO device_nicknames(mac,nickname,updated_at) VALUES(?,?,?)
                        ON CONFLICT(mac) DO UPDATE SET nickname=excluded.nickname,updated_at=excluded.updated_at""",
                        (mac, update.nickname, time.time()))
                else:
                    s.db.execute("DELETE FROM device_nicknames WHERE mac=?", (mac,))
                return decode(s.db.execute(DEVICE_SELECT + " WHERE d.mac=?", (mac,)).fetchone())
        finally:
            s.close()

    @app.get("/api/satellites")
    def satellites():
        observation = latest("satellites")
        rows = query("SELECT * FROM satellites ORDER BY present DESC,json_extract(data,'$.name'),mac")
        return {"items": [{**r.pop("data"), **r} for r in rows],
                "observation": observation, "stale": stale(observation, settings.status_interval),
                "enabled": demo or "satellites" in settings.enabled,
                "capability": query("SELECT * FROM capabilities WHERE name='satellites'")[0]}

    @app.get("/api/satellites/{mac}")
    def satellite_history(mac: str, hours: int = Query(24, ge=1, le=168)):
        rows = query("SELECT * FROM satellites WHERE mac=?", (mac.upper(),))
        if not rows:
            raise HTTPException(404, "Satellite not found")
        row = rows[0]
        satellite = {**row.pop("data"), **row}
        s = store()
        try:
            now = time.time()
            history = connection_history(s.db, mac.upper(), satellite['first_seen'],
                                         now-hours*3600, now, settings.status_interval, kind="satellites")
        finally:
            s.close()
        return {"satellite": satellite, "connection_history": history}

    @app.get("/api/devices/{mac}")
    def device_history(mac: str, limit: int = Query(200, ge=1, le=1000), hours: int = Query(24, ge=1, le=168)):
        device = query(DEVICE_SELECT + " WHERE d.mac=?", (mac.upper(),))
        if not device:
            raise HTTPException(404, "Device not found")
        rows = query("SELECT * FROM observations WHERE kind='devices' ORDER BY at DESC,id DESC LIMIT ?", (limit,))
        s = store()
        try:
            now = time.time()
            history = connection_history(s.db, mac.upper(), device[0]['first_seen'],
                                         now-hours*3600, now, settings.status_interval)
        finally:
            s.close()
        return {"device": device[0], "samples": [{"id": row["id"], "at": row["at"], "source": row["source"],
                "device": next((d for d in row["data"]["devices"] if d["mac"] == mac.upper()), None)} for row in rows],
                "limit": limit, "connection_history": history}

    @app.get("/api/events")
    def events(q: str = Query("", max_length=160), kind: str = Query("", max_length=80),
               hours: int = Query(24, ge=1, le=2160), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
               device_mac: str = Query('', pattern=r'^(?:[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})?$')):
        since = time.time() - hours*3600
        params = (since, kind, kind)
        where = "WHERE observed_at>=? AND (?='' OR kind=?)"
        truncated = False
        inventory = {d['mac']: d for d in query(DEVICE_SELECT)}

        def explain(row):
            detail = explain_event(row['message'])
            if row.get('change') and row['kind'] == 'dhcp_ip_changed':
                detail.update(kind='dhcp_ip_changed', title='IP address changed', routine=False,
                              explanation='Orbi reported a different DHCP address for the same MAC. This does not by itself indicate a disconnection or a security problem.')
            device = inventory.get(detail['mac'])
            return {**row, 'interpretation': detail,
                    'device': {k: device.get(k) for k in ('mac', 'name', 'nickname')} if device else None}

        if q or device_mac:
            # No plaintext search index. Decrypt a bounded recent candidate set in
            # process memory; expose truncation rather than claiming exhaustive search.
            rows = query(f"SELECT * FROM events {where} ORDER BY observed_at DESC,id DESC LIMIT 10001", params)
            truncated = len(rows) > 10000
            rows = [explain(r) for r in rows[:10000]]
            matches = [r for r in rows if (not device_mac or r['interpretation']['mac'] == device_mac.upper()) and q.casefold() in ' '.join([r['message'],
                       r['interpretation']['title'], (r['device'] or {}).get('nickname') or '',
                       (r['device'] or {}).get('name') or '']).casefold()]
            total, items = len(matches), matches[offset:offset+limit]
        else:
            items = [explain(r) for r in query(f"SELECT * FROM events {where} ORDER BY observed_at DESC,id DESC LIMIT ? OFFSET ?", (*params, limit, offset))]
            total = query(f"SELECT COUNT(*) AS count FROM events {where}", params)[0]['count']
        snapshot = latest('logs')
        retention_policy = snapshot['data'].get('retention_policy') if snapshot else None
        if snapshot:
            snapshot = {**snapshot, 'data': {'deduplication': snapshot['data'].get('deduplication'),
                                           'record_count': snapshot['data'].get('router_record_count', len(snapshot['data'].get('records', []))),
                                           'new_events': snapshot['data'].get('new_events'),
                                           'suppressed': snapshot['data'].get('suppressed', {})}}
        return {"items": items, "total": total, "snapshot": snapshot,
                "stale": stale(snapshot, settings.logs_interval), 'search_truncated': truncated,
                'storage': 'simulated' if demo else 'encrypted', 'retention_policy': retention_policy,
                'device_mac': device_mac.upper() or None,
                'summary': query('SELECT kind,COUNT(*) AS count FROM events WHERE observed_at>=? GROUP BY kind ORDER BY count DESC', (since,)),
                'hourly': query('SELECT CAST(observed_at/3600 AS INTEGER)*3600 AS at,kind,COUNT(*) AS count FROM events WHERE observed_at>=? GROUP BY 1,2 ORDER BY 1', (since,))}

    @app.get("/api/findings")
    def findings(limit: int = Query(100, ge=1, le=500)):
        return query("SELECT * FROM findings ORDER BY at DESC,id DESC LIMIT ?", (limit,))

    @app.get("/api/configuration")
    def configuration():
        return {"snapshot": latest("config"), "stale": stale(latest("config"), settings.config_interval),
                "changes": query("SELECT * FROM findings WHERE kind='configuration' ORDER BY at DESC LIMIT 100")}

    @app.get("/api/usage")
    def usage(hours: int = Query(24, ge=1, le=168)):
        return {"samples": query("SELECT * FROM observations WHERE kind='counters' AND at>=? ORDER BY at LIMIT 5041", (time.time()-hours*3600,)),
                "meter": latest("traffic"), "stale": stale(latest("traffic"), settings.config_interval),
                "capability": query("SELECT * FROM capabilities WHERE name='throughput'")[0]}

    @app.get("/api/health")
    def health():
        from .notifications import notification_health
        local = store()
        try:
            telegram = notification_health(local, settings.telegram_enabled)
        finally:
            local.close()
        caps = query("SELECT * FROM capabilities ORDER BY name")
        for cap in caps:
            cap["enabled"] = (settings.internet_checks_enabled or demo) if cap["name"] == "internet" else cap["name"] in settings.enabled
        runs = query("SELECT * FROM collection_runs ORDER BY started_at DESC,id DESC LIMIT 100")
        latest_runs = query("SELECT * FROM collection_runs WHERE id IN (SELECT MAX(id) FROM collection_runs GROUP BY group_name) ORDER BY group_name")
        return {"capabilities": caps, "runs": runs, "latest_runs": latest_runs,
                "intervals": {"logs": settings.logs_interval, "status": settings.status_interval, "configuration": settings.config_interval, "internet": settings.internet_check_interval},
                "retention_days": settings.retention_days, "tls_mode": settings.tls_mode,
                "router_timezone": settings.router_timezone or "unknown", "mode": "demo" if demo else "live",
                "telegram": telegram}

    @app.get("/api/observations/{identifier}")
    def observation(identifier: int):
        results = query("SELECT * FROM observations WHERE id=?", (identifier,))
        if not results:
            raise HTTPException(404, "Observation expired or not found")
        return results[0]

    dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/")
        def index():
            return FileResponse(dist / "index.html")
    return app
