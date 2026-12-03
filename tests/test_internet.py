import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from orbi.api import create_app
from orbi.config import Settings
from orbi.internet import TARGETS, check_due, ping, status
from orbi.store import Store


def probe(reply):
    return lambda target: {"target": target, "reply": reply, "error": "ping_unavailable" if reply is None else None}


def test_misses_recovery_restart_and_gap(store):
    settings = Settings(internet_checks_enabled=True)
    for at, state in [(100, "checking"), (160, "checking"), (220, "failing")]:
        assert check_due(store, settings, probe=probe(False), now=at)
        assert store.latest("internet")["data"]["state"] == state
    assert not check_due(store, settings, probe=lambda _: pytest.fail("too early"), now=221)
    reopened = Store(store.path)
    try:
        check_due(reopened, settings, probe=probe(False), now=280)
        assert reopened.latest("internet")["data"]["state"] == "failing"
        check_due(reopened, settings, probe=lambda t: probe(t == TARGETS[1])(t), now=340)
        assert reopened.latest("internet")["data"]["state"] == "reachable"
        check_due(reopened, settings, probe=probe(False), now=400)
        check_due(reopened, settings, probe=probe(False), now=1000)
        assert reopened.latest("internet")["data"]["consecutive_misses"] == 1
        assert status(reopened.latest("internet"), settings, now=1200)["state"] == "unknown"
        assert status(reopened.latest("internet"), settings, now=900)["state"] == "unknown"
        assert reopened.db.execute("SELECT COUNT(*) FROM findings WHERE kind='availability'").fetchone()[0] == 2
    finally:
        reopened.close()


def test_errors_do_not_become_outages_and_reset_streak(store):
    settings = Settings(internet_checks_enabled=True)
    check_due(store, settings, probe=probe(False), now=100)
    check_due(store, settings, probe=probe(None), now=160)
    assert store.latest("internet")["data"]["state"] == "unknown"
    check_due(store, settings, probe=probe(False), now=220)
    assert store.latest("internet")["data"]["consecutive_misses"] == 1
    def broken(_):
        raise RuntimeError("must never persist exception text")
    check_due(store, settings, probe=broken, now=280)
    assert "must never" not in str(store.latest("internet"))
    assert store.latest("internet")["data"]["state"] == "unknown"


def test_disabled_demo_and_interrupted_schedule(store, tmp_path):
    assert not check_due(store, Settings(), probe=lambda _: pytest.fail("disabled"))
    demo = Store(tmp_path / "demo.sqlite3", demo=True)
    try:
        assert not check_due(demo, Settings(internet_checks_enabled=True), probe=lambda _: pytest.fail("demo"))
    finally:
        demo.close()
    store.run_start("internet", 100)
    assert not check_due(store, Settings(internet_checks_enabled=True), probe=lambda _: pytest.fail("reserved"), now=110)
    store.recover()
    assert check_due(store, Settings(internet_checks_enabled=True), probe=probe(True), now=160)


@pytest.mark.parametrize("system,no_reply", [("Darwin", 2), ("Linux", 1)])
def test_bounded_ping_exit_codes(monkeypatch, system, no_reply):
    monkeypatch.setattr("orbi.internet.platform.system", lambda: system)
    monkeypatch.setattr("orbi.internet.shutil.which", lambda _: "/sbin/ping")
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=no_reply)
    monkeypatch.setattr("orbi.internet.subprocess.run", run)
    assert ping(TARGETS[0])["reply"] is False
    assert calls[0][0] == ["/sbin/ping", "-n", "-c", "1", TARGETS[0]]
    assert calls[0][1]["timeout"] == 3
    assert calls[0][1]["stdout"] == subprocess.DEVNULL
    monkeypatch.setattr("orbi.internet.subprocess.run", lambda *a, **k: SimpleNamespace(returncode=0))
    assert ping(TARGETS[0])["reply"] is True
    monkeypatch.setattr("orbi.internet.subprocess.run", lambda *a, **k: SimpleNamespace(returncode=17))
    assert ping(TARGETS[0])["reply"] is None
    def timeout(*a, **k):
        raise subprocess.TimeoutExpired("ping", 3)
    monkeypatch.setattr("orbi.internet.subprocess.run", timeout)
    assert ping(TARGETS[0])["reply"] is False
    monkeypatch.setattr("orbi.internet.shutil.which", lambda _: None)
    assert ping(TARGETS[0])["error"] == "ping_unavailable"
    with pytest.raises(ValueError):
        ping("example.com")


def test_api_stale_disabled_and_evidence(store, monkeypatch):
    settings = Settings(database=str(store.path), internet_checks_enabled=True)
    check_due(store, settings, probe=probe(True), now=100)
    monkeypatch.setattr("orbi.internet.time.time", lambda: 110)
    with TestClient(create_app(settings, demo=False)) as client:
        result = client.get("/api/overview").json()["internet"]
        assert result["state"] == "reachable"
        assert client.get(f'/api/observations/{result["observation"]["id"]}').json()["source"] == "icmp_from_collector"
        monkeypatch.setattr("orbi.internet.time.time", lambda: 300)
        assert client.get("/api/overview").json()["internet"]["state"] == "unknown"
        settings.internet_checks_enabled = False
        assert client.get("/api/overview").json()["internet"]["state"] == "unknown"


@pytest.mark.parametrize("values", [{"internet_checks_enabled": "true"}, {"internet_check_interval": True}, {"internet_check_interval": 59}, {"internet_check_interval": 3601}])
def test_settings_validation(values):
    with pytest.raises(ValueError):
        Settings(**values).validate()


def test_collector_checks_internet_despite_router_auth_failure(store, monkeypatch):
    from orbi.collector import Collector
    from orbi.parsing import CollectionError
    class FailedRouter:
        def __init__(self, settings):
            pass
        def login(self):
            raise CollectionError("authentication_failed")
    monkeypatch.setattr("orbi.internet.ping", probe(True))
    collector = Collector(Settings(enabled=["info"], internet_checks_enabled=True), store, FailedRouter)
    collector.run(once=True)
    assert collector.last_failures == {"info": "authentication_failed"}
    assert store.latest("internet")["data"]["state"] == "reachable"
