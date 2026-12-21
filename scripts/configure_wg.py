"""Run from the Windows checkout. Send just the application ID to the existing VPS."""

import re
import shlex
import subprocess
from pathlib import Path

from dotenv import dotenv_values

# SSH passes this fixed program as the command. The secret travels only on stdin.
REMOTE = r"""
import os, re, subprocess, sys, tempfile
from pathlib import Path

key = sys.stdin.buffer.read().strip()
if not re.fullmatch(rb'[a-zA-Z0-9_-]{8,128}', key):
    sys.exit("Invalid application ID format.")
env = Path('.env')
original = env.read_bytes()
if re.search(rb'(?m)^\s*(?:export\s+)?WG_(?:APPLICATION_ID|API_KEY)\s*=[^\r\n]*\S', original):
    sys.exit("Existing Wargaming setting found. Check it privately before replacing it.")

compose = ['sudo', '-n', 'docker', 'compose']
pipeline = [*compose, 'exec', '-T', 'pipeline', 'python', '-c']
validate = '''
import sys
from wows.client import WGClient
from wows.config import get_wg_settings
wg = get_wg_settings()
if wg.application_id:
    sys.exit("Pipeline already configured.")
wg_client = WGClient(sys.stdin.read().strip(), wg.base_url)
if not wg_client.get("account/list", search=wg.nickname, type="exact"):
    sys.exit("Account missing.")
'''
if subprocess.run([*pipeline, validate], input=key, capture_output=True).returncode:
    sys.exit("VPS pipeline or Wargaming account check failed. No settings changed.")

def install(content):
    with tempfile.NamedTemporaryFile(dir='.', delete=False) as tmp:
        tmp.write(content)
    os.replace(tmp.name, env)

if env.read_bytes() != original:
    sys.exit("VPS configuration changed during validation. Retry.")
updated = re.sub(rb'(?m)^[ \t]*(?:export[ \t]+)?WG_APPLICATION_ID[ \t]*=[ \t]*\r?$', b'', original)
install(updated + b'\nWG_APPLICATION_ID=' + key + b'\n')
restart = [*compose, 'up', '-d', '--no-deps', '--no-build', '--force-recreate', 'pipeline']
check = 'import sys; from wows.config import get_wg_settings; ' \
        'sys.exit(get_wg_settings().application_id.encode() != sys.stdin.buffer.read())'
if (subprocess.run(restart).returncode or
        subprocess.run([*pipeline, check], input=key, capture_output=True).returncode):
    install(original)
    subprocess.run(restart, check=True)
    sys.exit("Pipeline configuration failed. Restored previous settings.")
print("Wargaming ID validated and pipeline configured.", flush=True)
snapshot = '''
from analytics.config import get_settings
from analytics.pipeline import copy_db
from wows.jobs import daily_snapshot
from datetime import datetime, UTC
import duckdb
start = datetime.now(UTC).replace(tzinfo=None)
daily_snapshot()
path = copy_db(get_settings())
with duckdb.connect(str(path), read_only=True) as db:
    count = db.execute("SELECT count(*) FROM wg_snapshots JOIN wg_account_ship_stats_snapshots "
                       "USING (account_id, snapshot_at) WHERE kind = 'daily' AND snapshot_at >= ?",
                       [start]).fetchone()[0]
    if not count:
        raise RuntimeError("No fresh ship rows in the published copy.")
'''
if subprocess.run([*pipeline, snapshot], capture_output=True).returncode:
    sys.exit("ID installed. Snapshot or copy failed. Inspect the database before retrying.")
print("Daily snapshot job and database copy completed.")
"""


def main():
    settings = dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
    key = (settings.get("WG_APPLICATION_ID") or settings.get("WG_API_KEY") or "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{8,128}", key):
        raise SystemExit("Check WG_APPLICATION_ID or WG_API_KEY in the checkout's .env.")
    command = "cd ~/razorwave-studio && python3 -c " + shlex.quote(REMOTE)
    result = subprocess.run(
        ["ssh", "-T", "-o", "StrictHostKeyChecking=yes", "rw-vps", command], input=key.encode()
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
