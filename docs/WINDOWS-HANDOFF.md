# Razorwave Studio | Windows handover

**Migration completed.** Use [current operations](DEPLOY.md#existing-studio-server)
for the Wargaming transfer. Preserve local Windows changes before updating from main.
The original migration checklist below is historical. Do not repeat the database upload.

**21 December 2026 · branch `codex/strategy-dashboard` · base `2730a70`**

Start with Windows verification and a read-only inventory of the channel databases.
Keep the current streaming setup usable. Jack tests on Windows before merge to main.
Record the results and any remaining gaps in [build status](build/STATUS.md).

## What the Mac session delivered

- Studio is a separate, loopback-only website on port 8510. See [Studio setup](STUDIO.md).
  Home, Planner, Analytics, Opportunities, Library and Handbook share one navigation.
  Keep the existing Streamlit dashboard for its more detailed reports.
- The Mac preview uses synthetic analytics with a real Notion planner. The five-minute pull
  was verified against 14 records and six documents. Edits and idea creation were tested with
  simulated writes. **Even with demo analytics, Notion saves target real records.**
- Studio format overrides and effort entries use separate local JSON files for demo and real
  data. The offline briefing is a separate HTML export with a browser-local planner.
- Razorwave Live, OBS, audio, replays and input hooks stay on the Windows PC. The website
  does not depend on them. No streaming program needs to run during these checks.

## 1. Get the review branch

Run in PowerShell from the repo root. Check local work first. Preserve any existing changes.
If the local branch already exists, switch to it and fast-forward only if safe.

```powershell
git status -sb
git fetch origin
git switch --track origin/codex/strategy-dashboard
uv sync --locked
uv run pytest
uv run ruff check .
```

For an isolated demo, open a fresh PowerShell session at the checkout root. Use a new directory
under ignored `data` to avoid replacing any existing demo or private files.

```powershell
$env:RW_DATA_DIR = Join-Path $PWD ("data\studio-check-" + [guid]::NewGuid())
uv run python -m analytics demo
uv run python -m dashboard.studio --demo
```

Open [Studio](http://127.0.0.1:8510/). Check Formats, an override and reset, the chart
controls, video row clicks and outside-click dismissal. The planner and handbook can be
empty on a fresh checkout. Stop with Ctrl+C and close this temporary shell to drop the override.

## 2. Preserve the Windows history

1. In the normal project shell, resolve `RW_DATA_DIR` and `RW_SECRETS_DIR` using
   `analytics.config.get_settings()`. Check scheduled task arguments for alternate paths.
   Locate the primary `razorwave.duckdb`, the `data/playback` trial and any search/reporting
   databases. The December playback work used an isolated copy. A newer file can lack earlier history.
2. Arrange a time when local writers can close cleanly, including Live, selector, analytics and
   dashboards. Confirm DuckDB has closed cleanly before copying. If a WAL remains, preserve it
   alongside its database and resolve recovery on a copy. Never discard it.
3. Make dated, verified backups outside Git. Keep the Windows originals, reach imports, Studio
   exports, bulk downloads, reports, Wargaming snapshots and sessions. Use `Get-FileHash` with
   SHA256 on closed copies. Keep private data, account IDs, credentials and paths out of the PR.
4. Compare database copies with read-only DuckDB connections first. Check available tables,
   row counts and date ranges for `channel_daily`, `video_daily`, `video_playback_daily`,
   `video_reach`, `search_windows`, `bulk_files`, `experiments`, `wg_snapshots`,
   `wg_account_ship_stats_snapshots` and `wg_sessions`. Reconcile unique history on a working
   copy before choosing a migration source. Avoid summing overlapping reports.
5. Point `RW_DATA_DIR` at a working copy. **`analytics status` can migrate the schema.**
   Run `uv run python -m analytics status` on that copy, then
   `uv run python -m dashboard.studio` without the demo flag. Verify the date range, catalogue,
   retention, search and playback against known Windows figures. Check for sparse 28-day
   launch windows. Check the reporting gap if more than seven days have elapsed since refresh.
   Do not replace working channel history with a clean backfill.

## 3. Connect private sources separately

The Mac's `studio-sources.json`, Notion snapshot, local token and demo database are deliberately
absent from Git. For a combined test, transfer the private source configuration securely or
recreate it using [the source schema](STUDIO.md#configuration-and-manual-imports). Use the
Razorwave workspace and original Content data source. Provision the token separately via the
hidden prompt. Never paste it in chat. Verify the last sync and read the board before editing.
Only submit an idea Jack actually wants saved. Windows can validate YouTube analytics without
a Notion credential.

## 4. Resume the staged VPS migration when authorised

The last verified server state was a **source export** of `2730a70` in `~/razorwave-studio`.
The analytics image and private Streamlit dashboard passed a synthetic smoke test and were
stopped. Recheck the current state and available disk first. Windows SSH access must be
verified separately. Do not copy the Mac private key or change server access implicitly.

- Read the server's `MIGRATION.md`. Preserve its Compose override, build exclusions, resource
  limits and private binding. The `vps.ps1 update` shortcut assumes a Git checkout and direct
  Docker permissions. This server uses `sudo docker compose`. Leave other applications alone.
- Stage a **copy** in `incoming/`, compare SHA256 with Windows and verify the selected database
  before installing. Transfer only the required analytics OAuth files and approved analytics
  settings privately. Never upload the whole Windows environment or streaming credentials.
- On a working copy run the server checks from `MIGRATION.md` and compare counts and dates with
  Windows. Confirm Reporting and any missing date ranges. Keep the scheduler stopped if anything
  is missing. Keep backups and the original Windows stream database.
- Once validated, arrange a single daily scheduler, verify the next run at 03:00 UTC and check
  the consistent database copy and dashboard through an SSH tunnel. Record the outcome.
- **The VPS image serves Streamlit on loopback port 8501.** Hosting the new 8510 site is separate
  work requiring authenticated access, font packaging, private configuration and deployment tests.
  Never expose the unauthenticated development server publicly.

## Completion evidence

Report the tested commit, Windows test results, whether the real dashboard was checked, any
unresolved data discrepancies, and which services are actually running. Keep sensitive values
in private records. Distinguish the Windows review from deployment and from merge approval.
