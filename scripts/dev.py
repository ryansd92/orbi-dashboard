"""Supervise separate development processes; no collection in the web server."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("--demo", action="store_true")
args = parser.parse_args()
root = Path(__file__).resolve().parent.parent
os.chdir(root)
os.umask(0o077)
env = dict(os.environ)
commands = []
if args.demo:
    env["ORBI_DEMO"] = "1"
    env["ORBI_DATABASE"] = str(root / ".local/demo.sqlite3")
    # Demo ignores local live settings altogether, including credentials.
    env["ORBI_CONFIG"] = str(root / ".local/demo-config-not-used.toml")
    subprocess.run([sys.executable, "-m", "orbi.cli", "demo"], check=True, env=env)
else:
    env.pop("ORBI_DEMO", None)
    env.pop("ORBI_DATABASE", None)
    commands.append([sys.executable, "-m", "orbi.cli", "collect"])
commands.extend([[sys.executable, "-m", "orbi.cli", "serve"], ["npm", "run", "dev", "--prefix", "frontend"]])
children = []
stopping = False

def stop(*_):
    global stopping
    stopping = True

signal.signal(signal.SIGINT, stop)
signal.signal(signal.SIGTERM, stop)
try:
    for command in commands:
        children.append(subprocess.Popen(command, env=env, start_new_session=True))
    print("Orbi Observer: http://127.0.0.1:5178 — " + ("SIMULATED fixtures" if args.demo else "local live database"), flush=True)
    while not stopping and all(p.poll() is None for p in children):
        time.sleep(.5)
finally:
    for child in children:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
    for child in children:
        try:
            child.wait(timeout=12)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
    if not stopping and any(p.returncode for p in children):
        raise SystemExit("A development process exited; check the output above.")
