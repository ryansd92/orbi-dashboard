"""Opt-in IPv4 reachability checks. No DNS queries or router credentials."""
import platform
import shutil
import subprocess
import time

TARGETS = ("1.1.1.1", "8.8.8.8")


def ping(address):
    if address not in TARGETS:
        raise ValueError("Unapproved reachability destination")
    executable = shutil.which("ping")
    system = platform.system()
    if not executable or system not in {"Darwin", "Linux"}:
        return {"target": address, "reply": None, "error": "ping_unavailable"}
    try:
        # No shell, no DNS resolution, one ordinary echo request, bounded process.
        result = subprocess.run([executable, "-n", "-c", "1", address],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=3, check=False)
        if result.returncode == 0:
            return {"target": address, "reply": True, "error": None}
        if result.returncode == (2 if system == "Darwin" else 1):
            return {"target": address, "reply": False, "error": None}
        return {"target": address, "reply": None, "error": "ping_execution_failed"}
    except subprocess.TimeoutExpired:
        return {"target": address, "reply": False, "error": None}
    except OSError:
        return {"target": address, "reply": None, "error": "ping_execution_failed"}


def check_due(store, settings, *, probe=None, now=None):
    """Called under the collector lock; persist schedule and streak across restarts."""
    if store.demo or not settings.internet_checks_enabled:
        return False
    probe = probe or ping
    now = time.time() if now is None else now
    interval = settings.internet_check_interval
    last_run = store.db.execute("SELECT started_at FROM collection_runs WHERE group_name='internet' ORDER BY id DESC LIMIT 1").fetchone()
    if last_run and now < last_run[0] + interval:
        return False
    previous = store.latest("internet")
    run = store.run_start("internet", now)
    results = []
    for target in TARGETS:
        try:
            results.append(probe(target))
        except Exception:
            results.append({"target": target, "reply": None, "error": "ping_execution_failed"})
    misses = 0
    if any(r["reply"] is True for r in results):
        state = "reachable"
    elif any(r["reply"] is None for r in results):
        state = "unknown"
    else:
        continuous = previous and 0 <= now - previous["at"] <= interval * 2.5
        misses = min(3, (previous["data"]["consecutive_misses"] if continuous else 0) + 1)
        state = "failing" if misses >= 3 else "checking"
    with store.db:
        obs = store.add_observation("internet", {"state": state, "consecutive_misses": misses,
                                    "results": results}, "icmp_from_collector", now)
        store.capability("internet", "observed", "IPv4 ICMP from collector to 1.1.1.1 and 8.8.8.8; not Orbi WAN state, DNS, or website health.", now, obs)
        if previous and state in {"reachable", "failing"} and previous["data"]["state"] != state:
            store.finding("availability", "Internet reachability checks changed",
                          "IPv4 probes from the collector; failed checks do not prove an ISP outage.",
                          obs, now, previous["id"])
    error = "ping_execution_failed" if any(r["error"] for r in results) else None
    store.run_finish(run, "internet", now, obs, error)
    return True


def status(observation, settings, now=None, *, demo=False):
    now = time.time() if now is None else now
    enabled = settings.internet_checks_enabled or demo
    stale = not observation or not 0 <= now - observation["at"] <= settings.internet_check_interval * 2.5
    return {"enabled": enabled, "interval": settings.internet_check_interval,
            "state": observation["data"]["state"] if enabled and not stale else "unknown",
            "stale": stale, "observation": observation}
