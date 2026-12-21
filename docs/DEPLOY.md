# Deploying to the VPS

## Existing Studio server

The Windows migration is complete. The current VPS uses an exported source tree.
Do not use the fresh-install or Git pull instructions below on it. Keep the private
Compose override and Notion layer, the Compose file list in `.env`, Studio state,
credentials, databases and backups. Read the server's private `STUDIO-ACCESS.md`
before changing Caddy. Run `sudo docker compose ps` in the deployment directory.
The tracked `docker-compose.studio.yml` layers onto the base and private override.
Studio runs as UID 10001 with read-only access to the scheduler's published copy.
Preserve the group permissions on `data/copy`. Keep the streaming program on Windows.

Caddy authenticates the whole site behind Cloudflare. Its private socket forwards to
loopback. Validate the public Origin for POST before rewriting Host and Origin for
the loopback listener. Strip credentials at the proxy. Check for 401 on signed-out
API requests, 403 on cross-origin writes and a fresh authenticated planner sync.
Keep caching disabled. Never expose either Python listener directly.

### Updating a Studio web release

1. From a clean review commit, record the short Git SHA and run `uv run pytest`,
   `uv run ruff check .`, `node --test tests/studio_catalogue.test.cjs` and
   `uv run --with playwright python -m scripts.studio_browser` with Chrome installed.
   The browser run uses synthetic data, temporary loopback ports and a new profile.
2. Check the server's `REVISION`, container images, free space and published copy.
   Compare `git diff --name-status OLD NEW` with the **deployed source**. For a web-only
   release, explicitly select changed dashboard files and any necessary build files.
   Check each deployed file against `git show OLD:path` with line endings normalised.
   Resolve unexpected differences before proceeding. Handle removals and renames
   individually. Never overwrite private overrides, state, databases or secrets.
3. Create a private, dated backup directory outside the Docker build inputs. Save
   `REVISION` and the selected server files with `cp --parents`. Tag each running image
   by immutable ID before rebuilding, especially when the services differ. Record
   newly added files. Export only committed files using
   `git archive --format=tar --output=release.tar NEW -- PATHS` in a temporary folder
   on the workstation. Transfer the archive over SSH, inspect its paths, extract at
   the existing deployment root and verify the new file hashes. Preserve the server's
   allowlist in `.dockerignore`.
4. From the deployment root run the following with the actual commit in `NEW`.
   The pipeline service defines the shared build. Only the two web containers restart.

   ```bash
   sudo docker compose config -q
   sudo docker compose build --build-arg STUDIO_REVISION="$NEW" pipeline
   sudo docker compose up -d --no-deps --no-build studio dashboard
   sudo docker compose ps
   curl -fsS http://127.0.0.1:8501/analytics/_stcore/health
   ```

5. Check the Studio build in Status or `/api/health`. This identifies the Studio
   **image**. Verify dashboard and pipeline image IDs separately. Check that both web
   services use the published copy, that Formats and Reach render, and that Catalogue,
   Notion and data freshness still load. Record source SHA and service scope in
   `REVISION` and the handover. A normal web release leaves the scheduler running.
6. **Rollback** by restoring the saved code, build files and revision marker. Move
   additions aside. Retag the saved image for the affected service as
   `razorwave-studio:latest`, then run `sudo docker compose up -d --no-deps --no-build`
   with only that service. Repeat for a different prior image if needed. Recheck
   the same endpoints and record the outcome. Leave channel and planner history intact.

### Database recovery drill

Use a previously closed backup with no outstanding WAL. If a WAL exists, preserve
the pair and handle recovery separately. Bind only the backup read-only into a
disposable container running the deployed DuckDB version as the backup owner. Disable
networking, use a read-only root and allocate temporary storage in memory. Copy to
the temporary directory, compare SHA256, open the restored path read-only and
scan every base table. Check key counts and date ranges against the backup date.
Destroy only the disposable container. Keep the source backup unchanged. A readable
older backup proves recoverability up to its snapshot date, never later coverage.

### Analytics inside Studio

Studio's Analytics item shows the Streamlit pages (`dashboard/app.py`) in a frame, so the
sidebar stays. The Studio overlay starts Streamlit with `--server.baseUrlPath=analytics`, and
Caddy must serve `/analytics/*` from it behind the same login as the rest of the site. The
pages load Studio's fonts from `/Inter.ttf` and `/Montserrat.ttf`, which Caddy already sends to
Studio. The existing VPS already has the route and a dedicated analytics socket.
For a new installation, place a route like this inside the authenticated site block, before the Studio
`reverse_proxy`, adapting it to the private configuration in `STUDIO-ACCESS.md`:

```caddy
handle /analytics/* {
	reverse_proxy 127.0.0.1:8501 {
		# Streamlit uses a websocket and compares Origin with Host: rewrite both alike.
		header_up Host 127.0.0.1:8501
		header_up Origin http://127.0.0.1:8501
	}
}
```

Keep the same authentication, credential stripping and disabled caching as the Studio route,
and don't send `X-Frame-Options: DENY` or `frame-ancestors 'none'` on `/analytics/*`, or the
frame stays blank. Studio's own responses keep `frame-ancestors 'none'`. Where Caddy reaches Studio through a private socket, add a second socket and `systemd-socket-proxyd` pair forwarding to 127.0.0.1:8501 and proxy `/analytics/*` to it. Then check that
`/analytics/` returns 401 signed out, the Analytics page loads signed in, and the browser
console shows no websocket errors. For local testing, run Streamlit with
`--server.baseUrlPath analytics` and start Studio with
`RW_ANALYTICS_URL=http://127.0.0.1:8501/analytics/`.

`docker-compose.studio.yml` also mounts Studio's `studio-state` volume read-only in the
dashboard at `/app/studio-state`, so the analytics pages use Studio's format corrections and
production hours. Studio writes `formats.json` readable by its own group (10001). If a
private override runs the dashboard as another non-root user, add `group_add: ["10001"]` to the
dashboard there. Without it the dashboard can silently fall back to automatic formats.

**Database selection.** The Studio overlay sets `RW_STUDIO_USE_COPY=1` for both web
services. The dashboard reads `/app/data/copy/razorwave.duckdb` through its read-only
data mount. Studio reads the same file as `/app/studio/copy/razorwave.duckdb`. Check
both against the host's `data/copy/razorwave.duckdb` after changing mounts or permissions.
If the copy is missing, Analytics stays unavailable until publication. Keep the pipeline
on the primary database. Cached queries can take up to ten minutes to refresh.

For a smoke test, open Studio's Analytics page. Formats must load at
`/analytics/?embed=true`. Streamlit reserves the root for the default page.
Check a named page such as `/analytics/engagement?embed=true` separately.

### Enable Wargaming on the existing server

From the Windows checkout with the verified `rw-vps` SSH alias, run outside the
03:00 UTC collection window, while no database writer is active.

```powershell
uv run python scripts/configure_wg.py
```

The helper reads only `WG_APPLICATION_ID` or `WG_API_KEY` from the local `.env` for
transfer. It sends the value via SSH stdin, validates account lookup from the VPS,
preserves the other server settings and recreates only the pipeline. It refuses to
replace a configured ID. It runs a daily snapshot and checks for fresh ship rows in
the published copy. If the snapshot fails after installation, inspect the job
before retrying. The key stays configured for the next scheduled run.

The scheduler collects cumulative stats. Missing daily snapshots cannot be recreated
from current totals. Stream sessions require separate start and end actions.
Studio's editorial recommendations currently use YouTube and Notion data.

### Refresh requests from Studio

The Status page can ask the scheduler for an early YouTube refresh. Studio only creates
`data/requests/refresh`. The scheduler checks for it every minute, runs the daily refresh,
search and Reporting tasks, then publishes the copy. It skips the Wargaming snapshot, so
there stays one snapshot a day. It refuses requests within an hour of its last run,
counting the 03:00 run. Like `data/copy`, the folder belongs to the pipeline user (1000 in the
private override) with Studio's group (10001), and both may write. Create it before recreating:

```bash
mkdir -p data/requests && sudo chown 1000:10001 data/requests && sudo chmod 2770 data/requests
sudo docker compose up -d pipeline studio
```

Without the folder, or without `RW_REFRESH_REQUESTS=1` on Studio, the button stays hidden.
A refresh cannot fetch days YouTube has not reported yet, usually the last two to three.

## Fresh installation of the analytics services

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
ssh rw-vps "cd razorwave-studio && umask 077 && test ! -e .env && cp .env.example .env"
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
