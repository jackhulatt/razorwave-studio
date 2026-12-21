# Deploying to the VPS

> **Existing staged VPS** — follow the [Windows handover](WINDOWS-HANDOFF.md) first.
> The fresh-install instructions below assume a Git checkout. The staged server uses a
> source export and a private Compose override. Preserve those files and transfer only
> analytics credentials. This guide covers Streamlit, not the new Studio web application.

This moves the daily pipeline from your PC to the VPS. It runs in two containers of its own
(`razorwave-studio-pipeline-1` and `razorwave-studio-dashboard-1`), in its own folder, and doesn't
touch the EVE market analyser's containers. Allow about 30 minutes, most of it waiting for the
first run.

What runs where afterwards:

| | VPS | Your PC |
|---|---|---|
| Daily YouTube refresh, Wargaming snapshot | ✅ 03:00 UTC (11:00 Taipei) | stop running it |
| `wows session-start` / `session-end` | ✅ via `scripts\vps.ps1` | |
| Dashboard | ✅ over an SSH tunnel | optional, on a pulled copy |
| Chaos engine, ship selector | | ✅ (unchanged) |

The VPS database becomes the main one. Your PC keeps `data\razorwave.duckdb` for the stream tools,
and `scripts\vps.ps1 pull-data` brings a copy of the VPS database to `data\vps\` whenever you want
it for notebooks.

Commands marked **PC** go in PowerShell in your `razorwave-studio` folder. Commands marked
**VPS** go in an SSH session on the VPS.

## 1. Prepare your PC

**PC:** get the latest code, and check the database you'll copy up:

```powershell
git pull
uv sync
uv run python -m analytics status
```

`uv sync` matters: the VPS installs the exact versions in `uv.lock`, and both sides need the same
DuckDB version to read each other's database files.

Add an SSH alias so the helper script knows where the VPS is. Open `C:\Users\<you>\.ssh\config`
(create it if it's missing) and add:

```
Host rw-vps
    HostName <your VPS's IP or hostname>
    User <your VPS username>
```

Add an `IdentityFile` line if you log in with a key that isn't your default one. Test it:

```powershell
ssh rw-vps "docker ps --format '{{.Names}}  {{.Ports}}'"
```

You should see the EVE app's containers. **Check that nothing already uses port 8501.** If
something does, pick another port (say 8502) and set `RW_DASHBOARD_PORT=8502` in `.env` in step 3,
and also in PowerShell (`$env:RW_DASHBOARD_PORT=8502`) before you use `vps.ps1 dashboard`.

## 2. Clone the repo on the VPS

**VPS** (`ssh rw-vps`):

```bash
git clone https://github.com/jackhulatt/razorwave-studio.git ~/razorwave-studio
cd ~/razorwave-studio
mkdir -p secrets data
```

## 3. Copy secrets, settings and the database

First close anything on your PC that has the database open: the chaos engine, the ship
selector, and a local dashboard.

**PC:**

```powershell
scp .env rw-vps:razorwave-studio/.env
scp secrets\client_secret.json secrets\token.json rw-vps:razorwave-studio/secrets/
scp data\razorwave.duckdb rw-vps:razorwave-studio/data/
scp data\reach_2026-12-05.json rw-vps:razorwave-studio/data/
```

Copying the database keeps your Wargaming snapshots and stream sessions. These can't be fetched
again later, so a fresh `backfill` on the VPS would lose them.

**VPS:** check `.env`:

```bash
cd ~/razorwave-studio
nano .env
```

It needs `WG_APPLICATION_ID=...` (or `WG_API_KEY=...`), and `RW_DASHBOARD_PORT=` if you changed
the port. Compare it with `.env.example` for anything new. Leave `RW_DATA_DIR` and
`RW_SECRETS_DIR` as they are, or delete them: the container sets its own paths.

## 4. Build and run once by hand

**VPS:**

```bash
docker compose build
docker compose run --rm pipeline python -m analytics status
docker compose run --rm pipeline python -m analytics daily
```

The first `daily` takes a few minutes longer than usual. It also backfills **engaged views**
for every video's full history, once, which is how the existing database gets them. Then:

```bash
docker compose run --rm pipeline python -m analytics import-reach data/reach_2026-12-05.json
docker compose run --rm pipeline python -m wows snapshot-account
docker compose run --rm pipeline python -m analytics status
```

In the `status` output, look for **"Engaged views stored for N of N videos"**. If it says 0, YouTube
rejected the metric for your channel: the log from `daily` will show a warning. Everything else
still works, and the dashboard falls back to views.

## 5. Start it

**VPS:**

```bash
docker compose up -d
docker compose ps
docker compose logs --tail 20 pipeline
```

The log should end with `Next run at ...T03:00+00:00 UTC`. Run `docker ps` once more to check the
EVE containers are still up and unchanged.

## 6. Open the dashboard

**PC:**

```powershell
.\scripts\vps.ps1 dashboard
```

This opens an SSH tunnel and your browser at http://localhost:8501. Close the tunnel with Ctrl+C.
If PowerShell refuses to run the script, use
`powershell -ExecutionPolicy Bypass -File .\scripts\vps.ps1 dashboard`, or run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

Then **stop the pipeline on your PC**: if you set up a Windows scheduled task or a startup
shortcut for `analytics daily` or `schedule`, disable it. Two copies running daily would split
the data between two databases.

## Day to day (PC)

```powershell
.\scripts\vps.ps1 session-start "Thor grind"   # before a stream
.\scripts\vps.ps1 session-end                  # after it; re-run if Wargaming hasn't caught up
.\scripts\vps.ps1 ship Thor                    # stat card for guide research
.\scripts\vps.ps1 pull-data                    # copy the latest database to data\vps\
.\scripts\vps.ps1 status                       # row counts, last runs
.\scripts\vps.ps1 logs                         # recent pipeline log
.\scripts\vps.ps1 update                       # after pushing changes: git pull + rebuild
```

`pull-data` copies `data/copy/razorwave.duckdb`, a consistent copy that the scheduler writes
after each daily run. Copying the live file while the pipeline writes to it could give you a
broken copy. The previous pull is kept as `razorwave.duckdb.bak`. Open the copy in a notebook
with `duckdb.connect("data/vps/razorwave.duckdb", read_only=True)`, or start the dashboard on it:

```powershell
$env:RW_DATA_DIR = "data/vps"; uv run streamlit run dashboard/app.py
```

For Parquet files instead, use
`ssh rw-vps "cd razorwave-studio && docker compose run --rm -T pipeline python -m analytics export"`
and then `scp -r rw-vps:razorwave-studio/data/exports data\`.

## When something goes wrong

- **"Token is invalid and cannot be refreshed"** in the logs: on the PC run
  `uv run python -m analytics auth`, copy `secrets\token.json` up again (step 3), then run
  `.\scripts\vps.ps1 update`. The consent screen is "In production", so this should only happen if
  you revoke access or change your Google password.
- **"Database is busy... waiting"**: another command is writing. The daily run takes a few
  minutes from 03:00 UTC; commands wait for it to finish (up to 5 minutes).
- **The dashboard says the pipeline is updating**: refresh it a minute later.
- **Port already in use** on `docker compose up`: set `RW_DASHBOARD_PORT` (see step 1).
- **Disk space**: logs are capped at 30 MB per container. The database is a few MB and grows
  slowly; check it with `du -sh ~/razorwave-studio/data`.
- **Change the schedule**: `RW_SCHEDULE_UTC_HOUR` in `.env`, then `docker compose up -d`.
