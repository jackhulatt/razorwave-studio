# Razorwave Studio

Creator tooling for the [Razorwave](https://www.youtube.com/@RazorwaveTV) YouTube channel.

The first module is an **analytics pipeline**: it pulls channel and per-video data from the
YouTube Data and Analytics APIs into DuckDB every day, and a Streamlit dashboard answers the
questions that drive what gets made next:

- **Monetisation**: subscribers, rolling 365-day long-form watch hours and 90-day Shorts views
  against the YouTube Partner Programme thresholds, with the current pace.
- **Formats**: which series perform best (Idiot's Guides, tier lists, crate openings, streams,
  Shorts...), compared on first-28-day views so old and new videos are on equal terms. Also
  CTR, % viewed, subscribers per 1k views and where the views come from.
- **Upload timing**: median 28-day views by weekday and time slot, in any timezone.
- **Retention**: each video's audience curve against its format's median, the share still
  watching at 0:30, and the biggest drop-off timestamps to check in the edit.

Editing helpers (silence cutting, stream highlight detection, Shorts cutting) are next.

```mermaid
flowchart LR
    A[YouTube Data API] --> P[analytics pipeline<br/>daily, Docker on VPS]
    B[YouTube Analytics API] --> P
    P --> D[(DuckDB)]
    D --> S[Streamlit dashboard]
    D --> E[Parquet exports]
```

## Layout

| Path | What it is |
|---|---|
| `analytics/youtube.py` | Data API: channel snapshot, full upload list, video metadata |
| `analytics/reports.py` | Analytics API queries (daily metrics, retention, traffic, CTR) |
| `analytics/classify.py` | Title rules that tag each video's format and game |
| `analytics/db.py` | DuckDB schema, upserts and the analysis views |
| `analytics/pipeline.py` | `backfill` and `daily` jobs, reclassify, Parquet export |
| `analytics/demo.py` | Synthetic data so the dashboard runs without API access |
| `wows/` | World of Warships data from the Wargaming API: ships, stat cards, account snapshots, stream-session diffs |
| `chaos/` | Chaos engine (prototype): restriction effects for streams, solo triggers, OBS overlay, event log |
| `dashboard/app.py` | Streamlit dashboard |
| `tests/` | Unit tests plus an end-to-end run against fake Google clients |

## Setup

### 1. Google Cloud (one time, about 10 minutes)

1. Create a project at <https://console.cloud.google.com/>.
2. **APIs & Services → Library**: enable **YouTube Data API v3** and **YouTube Analytics API**.
3. **OAuth consent screen**: user type *External*, add your own Google account as a test user.
   Then **publish the app** ("In production"). Apps left in *Testing* get refresh tokens that
   expire after 7 days, which would break the daily job. Google shows an "unverified app"
   warning when you sign in; that's expected for a personal tool.
4. **Credentials → Create credentials → OAuth client ID → Desktop app**. Download the JSON and
   save it as `secrets/client_secret.json`.

### 2. Run locally (Windows, macOS or Linux)

```bash
uv sync                              # or: pip install -e .
uv run python -m analytics auth      # opens a browser; sign in with the channel's account
uv run python -m analytics backfill  # full history, a few minutes
uv run streamlit run dashboard/app.py
```

No credentials yet? `uv run python -m analytics demo` builds a synthetic database, and the
dashboard shows it with a "demo data" banner.

Other commands: `daily`, `status`, `export`, `reclassify` (`python -m analytics --help`).

### 3. Deploy to the VPS

```bash
# on the VPS
git clone https://github.com/<you>/razorwave-studio.git && cd razorwave-studio
mkdir -p secrets data && cp .env.example .env
# from your PC: copy the token created by `auth`
scp secrets/client_secret.json secrets/token.json you@vps:~/razorwave-studio/secrets/
# then, on the VPS
docker compose run --rm pipeline python -m analytics backfill
docker compose up -d --build
```

The `pipeline` service refreshes daily at `RW_SCHEDULE_UTC_HOUR` (default 03:00 UTC, 11:00
Taipei). The dashboard is bound to the VPS's localhost only; open it through an SSH tunnel:

```bash
ssh -L 8501:localhost:8501 you@vps   # then browse to http://localhost:8501
```

To analyse the data elsewhere (or share it with Claude), run
`docker compose run --rm pipeline python -m analytics export` and copy `data/exports/*.parquet`.

## World of Warships data (`wows/`)

Pulls the Wargaming public API (EU by default) into the same `data/razorwave.duckdb`, in `wg_` tables.
Needs `WG_APPLICATION_ID` (or `WG_API_KEY`) in `.env`; `WG_REGION` and `WG_NICKNAME` are optional.

```bash
uv run python -m wows sync-encyclopedia          # ship list + stock stats (~11 requests; rerun after patches)
uv run python -m wows ship Thor                  # stat card for guide research (+ your own record in it)
uv run python -m wows session-start "no zoom"    # before a stream
uv run python -m wows session-end                # after: per-ship diff vs your lifetime average
uv run python -m wows session-diff [ID]          # re-print a session
uv run python -m wows snapshot-account           # manual snapshot (the scheduler takes one daily)
```

| Table | Contents |
|---|---|
| `wg_ships` | Every ship: tier, nation, class, premium/special flags, price, description |
| `wg_ship_profiles` | Default (stock) profile: HP, mobility, concealment, guns, torpedoes, secondaries, AA; `raw_json` keeps every field |
| `wg_account` | Account ID for `WG_NICKNAME`, looked up once |
| `wg_snapshots` | One row per snapshot (daily / session-start / session-end / manual) with Wargaming's `stats_updated_at` |
| `wg_account_ship_stats_snapshots` | Per-ship running totals at each snapshot: battles, wins, damage, kills, XP, survival, hits… |
| `wg_sessions` | Stream sessions: start and end snapshot |

Things to know:

- **Random battles only.** Stats come from the `pvp` block of `ships/stats`; co-op, ranked and operations aren't counted.
- **The API gives running totals, not battles.** A session diff is end minus start. Wargaming can take a few
  minutes to catch up after a battle: if the diff looks short, run `session-end` again (it replaces the end snapshot).
- **Stock profiles.** Ship stats are the default configuration; upgrades, captain skills and signals change them
  in game. Per-ship consumables aren't in the public API.
- `analytics schedule` takes a Wargaming snapshot after the daily YouTube refresh (skipped if no key is set).

## Notes and caveats

- **YPP numbers are estimates.** YouTube counts public long-form watch hours only; the pipeline
  excludes Shorts but can't see watch time on videos that have since gone private or been
  deleted. Studio's Earn tab is the official figure.
- **Formats come from title rules** in `analytics/classify.py`. When a new series starts, add a
  rule there and run `python -m analytics reclassify`.
- **CTR and impressions** aren't available from the Analytics API for this channel. Export them
  from YouTube Studio (for example through vidIQ) as JSON and load them with
  `python -m analytics import-reach data/reach.json`.
- YouTube revises the last few days of numbers, so the daily job re-fetches the last
  `RW_REFRESH_DAYS` (default 7). Retention and traffic are refreshed daily for videos under
  60 days old and for everything on Mondays.
- Credentials (`secrets/`, `.env`) and channel data (`data/`) are git-ignored.

## Development

```bash
uv sync --group dev
uv run pytest
uv run ruff check .
```

## Chaos engine (`chaos/`, prototype)

Stream challenges for World of Warships: it blocks your own keys or scroll wheel and covers
parts of the screen, triggered by a random timer or a wheel you spin. **It only restricts.** It
never sends input to the game, reads game memory or touches the game process.

```powershell
# Windows, in an *administrator* terminal, from the repo folder
uv sync
uv run python -m chaos list                  # effects, hotkeys, resolved screen regions
uv run python -m chaos calibrate minimap     # drag a box over the minimap; Enter saves
uv run python -m chaos calibrate crosshair
uv run python -m chaos run --dry-run         # everything except blocking; covers show as red outlines
uv run python -m chaos run                   # the real thing
```

| Hotkey | Does |
|---|---|
| **Ctrl+Alt+F12** | **Kill switch**: clears every effect instantly. It can't be blocked |
| Ctrl+Alt+F9 | Spin the wheel (e.g. at battle start) |
| Ctrl+Alt+F10 | Random timer on/off |
| Ctrl+Alt+F11 | Dry run on/off |

Effects in the WoWS profile (`chaos/profiles/wows.toml`; durations, weights and keys are all editable):
no zoom (Shift + scroll wheel), no reverse (S), no consumables (R/T/Y), no minimap, no crosshair
(screen covers) and blackouts (random 3-second full-screen blackouts).

**Safety.** Every effect auto-expires (hard cap 300 s). Nothing is enforced unless a WoWS window
is focused, so alt-tabbing gives you your PC back, and the covers hide too. If the app freezes,
blocking lapses within a second (watchdog). If it crashes, Windows removes the hooks. A key
you're already holding when an effect starts is still released normally, so no stuck keys.

**Game setup.** Run WoWS in **borderless windowed** mode on the primary monitor (exclusive
fullscreen draws over the covers). The app runs elevated so it can block keys even if WoWS runs
as admin.

**OBS** (the server is localhost-only):

| Browser source | URL | Size |
|---|---|---|
| HUD: active effects + countdowns, slot-reel roll, status. Two looks: `/?style=reels` (default) or `/?style=wows` | `http://localhost:8765/` | 1920×1080 |
| Screen-cover mirror (only with **Game Capture**, which can't see the cover windows) | `http://localhost:8765/masks` | canvas size, above the game |
| Control panel (buttons; also works as a custom browser dock) | `http://localhost:8765/control` | any |

The HUD uses the channel's synthwave colours with thumbnail-style type (Anton, OFL licence, bundled in
`chaos/web/fonts/`, so OBS needs no internet for it).

**Event log.** `data/chaos/logs/events-YYYYMMDD-HHMMSS.jsonl` gets one line per event: `ts`
(wall clock with UTC offset) and `t` (seconds since the session started), plus the event:
`session_start`, `effect_start` / `effect_end` (with source and reason), `spin_start` /
`spin_result`, `trigger`, `kill_switch`, `focus_change`, `timer_toggle`, `dry_run_toggle`,
`session_end`. Brief 07 turns this into Resolve markers.

Not in the prototype yet: Streamer.bot chat votes, the death-penalty wheel, OBS recording
timecodes in the log, and the plugin interface (the engine already has `add_listener` and
`register_effect` hooks for brief 03 and brief 04).
