# Razorwave Studio

For ranking videos, run `start_tierlist.bat`. See the [tier list desk and OBS guide](tierlist/README.md).

Creator tooling for the [Razorwave](https://www.youtube.com/@RazorwaveTV) YouTube channel.

Razorwave Studio combines a Windows streaming assistant with a Python analytics pipeline
and a [content strategy briefing](#content-strategy-briefing). The live app coordinates OBS,
ship selection and replay results. The analytics tools help decide what to make next.

- **Monetisation**: subscribers, rolling 365-day long-form watch hours and 90-day Shorts views
  against the YouTube Partner Programme thresholds, with the current pace.
- **Formats**: which series perform best (Idiot's Guides, tier lists, crate openings, streams,
  Shorts...), compared on first-28-day views so old and new videos are on equal terms. Also
  CTR, % viewed, subscribers per 1k views and where the views come from.
- **Upload timing**: median 28-day views by weekday and time slot, in any timezone.
- **Retention**: each video's audience curve against its format's median, the share still
  watching at 0:30, and the biggest drop-off timestamps to check in the edit.

## Studio website

See the [Studio roadmap](docs/STUDIO-ROADMAP.md) for the current milestone and
[build status](docs/build/STATUS.md) for the latest handover.

**Continuing on Windows?** Start with the [Windows handover](docs/WINDOWS-HANDOFF.md).
The migration is complete. See [production operations](docs/DEPLOY.md#existing-studio-server) before updating the server.

Run `uv run python -m dashboard.studio --demo` and open [Studio](http://127.0.0.1:8510).
On a fresh checkout first run `uv run python -m analytics demo` to generate synthetic data.
Omit `--demo` to read the configured channel database. The flag only switches analytics.
The planner and handbook use a separate private Notion snapshot. With a connected token,
**planner saves edit real Notion records even with demo analytics**.

The preview is a loopback-only development server without a login. Keep it on a trusted
machine. The existing VPS deployment is described in [DEPLOY.md](docs/DEPLOY.md).
**Analytics** embeds eleven Streamlit reports. **Catalogue** lets you correct formats and
record production hours. See [Studio setup](docs/STUDIO.md) to run both local services,
connect private imports and check report coverage.

## Where each application runs

**Razorwave Studio** is the private channel website running on the VPS. It brings together YouTube
analytics, strategy, the Notion planner, editorial standards and operating procedures. It can show
how a published livestream performed using YouTube data.

**Razorwave Live** runs on demand on the Windows streaming PC. OBS control, microphones, audio
presets, overlays, hotkeys, ship selection, chaos and replay processing stay local. Live must work
when the VPS is offline. A future Setup page in Live will bring streaming settings together.

The website has no streaming controls or device settings. It requires no connection to Live.
Wargaming account snapshots come directly from the API.

## How the tools connect

Studio reads a published database copy so the scheduler can update the primary database.
The diagram describes software capabilities, independent of which jobs are running on a server.

```mermaid
flowchart LR
    Y[YouTube Data and Analytics APIs] --> P[Python collection jobs]
    R[YouTube Reporting API] -->|Optional bulk reports| P
    W[Wargaming API] --> S[Account snapshots]
    P --> D[(DuckDB)]
    S --> D
    D --> A[Streamlit analytics]
    D --> B[Strategy rules]
    B --> H[Offline HTML briefing]
    D --> E[Weekly reports and Parquet exports]
    B --> L[Studio website]
    N[Notion planner and handbook] --> L
    L -->|Explicit planner saves| N
    L --> U[Caddy authentication and HTTPS]
    U --> C[Mac, Windows and mobile browsers]
```

See [Project information and résumé notes](docs/PROJECT-INFO.md) for the architecture,
implementation evidence, deployment status and example résumé bullets.

## Layout

| Path | What it is |
|---|---|
| `analytics/youtube.py` | Data API: channel snapshot, full upload list, video metadata |
| `analytics/reports.py` | Analytics API queries (daily metrics, retention, traffic, CTR) |
| `analytics/classify.py` | Title rules that tag each video's format and game |
| `analytics/db.py` | DuckDB schema, upserts and the analysis views |
| `analytics/pipeline.py` | `backfill` and `daily` jobs, reclassify, Parquet export, `copy-db`, `import-reach` |
| `analytics/periods.py` | The comeback date and the view-count change date, for dashboard filters |
| `analytics/demo.py` | Synthetic data so the dashboard runs without API access |
| `wows/` | World of Warships data from the Wargaming API: ships, stat cards, account snapshots, stream-session diffs |
| `chaos/` | Chaos engine (prototype): restriction effects for streams, solo triggers, OBS overlay, event log |
| `selector/` | Ship selector: spins one of Jack's ships from filters and pools, OBS spin / ship card / banner |
| `streamui/` | Shared stream UI: theme (colours, Anton font, card styles), sounds, live-update hub for the tools |
| `dashboard/app.py` | Streamlit dashboard |
| `scripts/vps.ps1` | Run things on the VPS from Windows: sessions, dashboard tunnel, pull-data |
| `docs/` | [Deploying to the VPS](docs/DEPLOY.md), [the monthly CTR refresh](docs/CTR-REFRESH.md) |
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

Other commands: `daily`, `status`, `export`, `copy-db`, `reclassify`, `reach-ids`,
`import-reach FILE` (`python -m analytics --help`).

### 3. Deploy to the VPS

Step-by-step instructions, including copying the database up and back: **[docs/DEPLOY.md](docs/DEPLOY.md)**.
On the existing server, preserve private configuration and the Compose overrides. Never upload the entire Windows environment.

- The `pipeline` container runs `daily` at `RW_SCHEDULE_UTC_HOUR` (default 03:00 UTC, 11:00
  Taipei), then the Wargaming snapshot, then `copy-db`.
- The dashboard is bound to the VPS's localhost. Open it with `.\scripts\vps.ps1 dashboard` (an
  SSH tunnel).
- `scripts/vps.ps1` runs stream sessions, ship cards, `pull-data` (the latest database to
  `data\vps\`), `import-reach`, `status`, `logs` and `update` from your PC.
- The images install the exact versions in `uv.lock`, so the VPS and your PC can read each other's
  DuckDB files.
- The scheduler, the dashboard and one-off commands share one DuckDB file. Each one opens it
  briefly and waits if another process is writing.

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
- **Engaged views vs views.** Since 27 Aug 2026 YouTube counts long-form views from the first
  frame (about 1.7-1.9x more than before). `video_daily.engaged_views` (views past the first few
  seconds) isn't affected, so the dashboard compares formats and upload slots on **engaged views
  in the first 28 days** by default. Choose views under **Filters**. Databases from
  before this change are backfilled automatically: the next `daily` run fetches each video's full
  engaged-view history once. If YouTube ever rejects the metric, the run logs a warning, carries
  on without it, and the dashboard falls back to views.
- **CTR and impressions** aren't available from the Analytics API for this channel. They come
  from YouTube Studio through vidIQ about once a month and are loaded with `import-reach`: see
  [docs/CTR-REFRESH.md](docs/CTR-REFRESH.md).
- **Dashboard filters** (sidebar): the period (all time, since the comeback, since the
  view-count change, or a custom date) and whether unlisted and private videos count in the
  Formats and Upload timing comparisons (off by default). "The comeback" is the first WoWS upload
  after the longest break between WoWS uploads; set `RW_COMEBACK_DATE=YYYY-MM-DD` in `.env` to
  pin it.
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

**Going live? See [`chaos/STARTUP.md`](chaos/STARTUP.md)** for the short start-up checklist.

Stream challenges for World of Warships: it blocks your own keys or scroll wheel and covers
parts of the screen, triggered by a random timer or a wheel you spin. **It only restricts.** It
never sends input to the game, reads game memory or touches the game process.

Quickest start: double-click `start_chaos.bat` (asks for admin, then runs `chaos run`).

```powershell
# Windows, in an *administrator* terminal, from the repo folder
uv sync
uv run python -m chaos list                  # effects, hotkeys, resolved screen regions
uv run python -m chaos calibrate minimap     # drag a box over the minimap; Enter saves
uv run python -m chaos calibrate crosshair
uv run python -m chaos run --dry-run         # everything except blocking; covers show as red outlines
uv run python -m chaos run                   # the real thing
```

The app opens in **READY**: nothing rolls until you press Start (control page or Ctrl+Alt+F7), or pass `--start`.
**Pause** freezes everything (effect countdowns, cooldowns, the timer, an open vote) and unblocks your keys; Resume
carries on where it left off. **Stop** clears everything and goes back to READY. **Reset** clears effects and
cooldowns and restarts the timer.

The control page's **Settings** panel edits the time between rolls, reel spin time, max effects at once, cooldown,
vote length and voters needed, and per effect: on/off, duration and odds (1 = normal, 0 = never; switched-off
effects can still be fired by hand). Saved changes apply immediately and are kept in `data/chaos/settings.json`;
"Reset to defaults" goes back to the profile.

| Hotkey | Does |
|---|---|
| **Ctrl+Alt+F12** | **Kill switch**: clears every effect instantly. It can't be blocked |
| Ctrl+Alt+F7 | Start / pause / resume |
| Ctrl+Alt+F9 | Roll (e.g. at battle start); in chat mode it opens a chat vote |
| Ctrl+Alt+F10 | Random timer on/off |
| Ctrl+Alt+F11 | Dry run on/off |
| Ctrl+Alt+F8 | Switch random mode ↔ chat mode |

Effects in the WoWS profile (`chaos/profiles/wows.toml`; durations, weights, keys and regions are all editable):

| Group | Effects |
|---|---|
| Driving | NO BRAKES (S: throttle only goes up), CRUISE CONTROL (W+S), RIGHT TURNS ONLY (A+Q), LEFT TURNS ONLY (D+E) |
| Weapons & controls | NO ZOOM (Shift + wheel), AMMO LOCK (1+2), NO TORPEDOES (3), NO TARGET LOCK (X), NO FREE CAM (right mouse), HOLD FIRE (left mouse, 12 s), NO CONSUMABLES (R T Y U I) |
| Screen | NO MINIMAP (cover + M, +/- blocked), NO CROSSHAIR, TUNNEL VISION, LETTERBOX, HALF BLIND (random side), NO SCOREBOARD, NO HUD |
| Gags | TECHNICAL DIFFICULTIES: 3-second gag screens at random (test card "PLEASE STAND BY", endless buffering at 99%, *blink*, SPLASH!) |

Timings are tuned to be funny without wrecking the team: anything that can cost the battle (HOLD FIRE 10 s,
NO CONSUMABLES 45 s, NO BRAKES, turn locks, blindness effects ~30 s) is short and rarer; mild ones (NO SCOREBOARD,
NO FREE CAM, LETTERBOX, NO TARGET LOCK) last longer and come up more often. The default pace is **steady** (a roll
every 2–4 min, max 2 at once); the control page has **light** (every 4–6 min, 1 at a time) and **chaotic**
(every 1–2 min, durations ×0.75) presets.

**Sound.** The HUD plays synthesised sound effects (no audio files): reel ticks that slow with the reel and a hit
when it lands, a chime when a vote opens and ticks for its last 3 seconds, a sweep when an effect ends, a
power-down for the kill switch and a burst of static on each gag screen. Two styles, **synth** and **arcade**
(or off), plus volume, on the control page, with test buttons. In OBS tick *Control audio via OBS* on the browser
source and set it to *Monitor and Output* (Advanced Audio Properties) to hear it yourself.

Covers are drawn in the overlay's style (navy panel, sunset edge, faint grid) with one dry line each ("vibes only." on
the minimap, crosshair, scoreboard and HUD covers). Edit `caption` in the profile.

Left/right turns can't be active together, nor NO BRAKES with CRUISE CONTROL. Calibrate `scoreboard` and `hud`
as well as `minimap` and `crosshair`, since their default boxes are guesses.

**Random mode vs chat mode.** In random mode the timer and the roll hotkey spin the CHAOS ROLL reel over every
eligible effect. In chat mode they open a 20-second vote between 3 effects instead; chat types 1, 2 or 3 (one vote
per person, last one counts). If at least 3 different people vote, the result is drawn in proportion to the votes
(6 of 10 votes = 60% chance); otherwise it's a random pick between the three. Either way the reel then rolls
between the three options. With nobody in chat, chat mode behaves like random mode.

Chat comes from **Streamer.bot**'s WebSocket server (`ws://127.0.0.1:8080/`, Twitch + YouTube merged; set
under Servers/Clients → WebSocket Server). If its authentication is on, put the password in `.env` as
`STREAMERBOT_PASSWORD`. Every rolled effect is announced in chat ("CHAOS ROLL: NO BRAKES (60s). Throttle can only go up,
no slowing down.") and shown on screen under the reel; in chat mode each vote is announced with its options.
Posting uses Streamer.bot's SendMessage, which **requires WebSocket authentication to be on**; without it chat is
read-only (votes still work) and the control page says so. Nothing is posted in dry run, or for effects fired from
the control page. Turn posting off with `post_messages = false` in the profile. The app reconnects on its own, so start order doesn't matter; the HUD shows
CHAT OFFLINE in chat mode while it can't reach Streamer.bot. All votes go into the event log.

**Safety.** Every effect auto-expires (hard cap 300 s). Keys are only ever blocked while a WoWS window is
focused, so alt-tabbing always gives you your keyboard and mouse back. By default the timer, rolls, votes and
screen covers keep going while you're tabbed out (`rolls_when_unfocused` / `covers_when_unfocused` in the profile;
the covers are click-through). The OBS overlay looks exactly the same whether you're tabbed in or out; only the
control page shows whether the game is focused. If the app freezes,
blocking lapses within a second (watchdog). If it crashes, Windows removes the hooks. A key
you're already holding when an effect starts is still released normally, so no stuck keys.

**Game setup.** Run WoWS in **borderless windowed** mode on the primary monitor (exclusive
fullscreen draws over the covers). The app runs elevated so it can block keys even if WoWS runs
as admin.

**OBS** (the server is localhost-only):

| Browser source | URL | Size |
|---|---|---|
| HUD: active effects as mini slot reels with countdowns, CHAOS ROLL reel, status. Set it to your **canvas size** (e.g. 2560×1440); it scales itself, no custom CSS | `http://localhost:8765/` | canvas size |
| Screen-cover mirror (only with **Game Capture**, which can't see the cover windows) | `http://localhost:8765/masks` | canvas size, above the game |
| Control panel (buttons; also works as a custom browser dock) | `http://localhost:8765/control` | any |

The HUD uses the channel's synthwave colours with thumbnail-style type (Anton, OFL licence, bundled in
`chaos/web/fonts/`, so OBS needs no internet for it).

**Event log.** `data/chaos/logs/events-YYYYMMDD-HHMMSS.jsonl` gets one line per event: `ts`
(wall clock with UTC offset) and `t` (seconds since the session started), plus the event:
`session_start`, `effect_start` / `effect_end` (with source and reason), `spin_start` /
`spin_result`, `trigger`, `vote_start` / `vote_cast` / `vote_end` (counts, voters, decided by chat or
random), `mode_change`, `chat_status`, `kill_switch`, `focus_change`, `timer_toggle`, `dry_run_toggle`,
`session_end`. Brief 07 turns this into Resolve markers.

Not in the prototype yet: the death-penalty roll, OBS recording
timecodes in the log, and the plugin interface (the engine already has `add_listener` and
`register_effect` hooks for brief 03 and brief 04).

## Ship selector (`selector/`)

Picks one of Jack's ships at random, with filters and themed pools, and shows it on stream: a wheel (12 ships or
fewer) or slot reel, then a ship card with his record in it. Works solo with a hotkey; viewer triggers through
Streamer.bot come in phase 2. Same look as the chaos HUD (shared `streamui/` theme).

Quickest start: double-click `start_selector.bat` (no admin needed), then open http://localhost:8766/selector.

```powershell
uv run python -m selector run          # server on 127.0.0.1:8766 + hotkeys
uv run python -m selector pools        # what each preset would pick from right now (no server)
```

| Hotkey | Does |
|---|---|
| Ctrl+Alt+F5 | Spin with the current preset (while a result is showing: reroll) |
| Ctrl+Alt+F6 | Lock in the result (shows the corner banner) |

**OBS browser sources** (canvas size, e.g. 2560×1440; they lay out on 1920×1080 and scale):
`http://localhost:8766/spin` (wheel/reel, top centre), `/card` (ship card for 15 s; `?pos=left|center`,
`?stay=1`), `/banner` (current ship + challenge while locked in; `?pos=tl|tr|bl|br`, default top right).
Tick *Control audio via OBS* on `/spin` and `/card` for the sounds.

**Owned ships.** Wargaming's public API lists every ship you have stats for: that includes ships you've sold and
misses ships you've never played in any mode. So:
1. **Sign in with Wargaming** (button on the control panel; it's Wargaming's own login page): the selector then
   asks for your exact port. The token is kept in `secrets/wg_token.json` (git-ignored), lasts 14 days and renews
   itself whenever the selector refreshes with under 7 days left.
2. If the token lapses, it uses the last port list it fetched (up to 30 days old), then the public list.
3. `data/selector/owned.toml` fixes the list by hand in every mode: `add = ["Thor"]`, `remove = ["Montana"]`.
`[Bracketed]` test/rental ships are left out unless a filter includes them.

**Pools** (`selector/presets.toml`; save your own from the control panel to `data/selector/presets.json`):
any ship, worst ships, comfort ships, least played, dusty (not played for 6+ months), never won in, recently
played, tier X only. "Worst" and "comfort" compare each ship with **your own** battle-weighted average for its
class and tier (win rate and average damage, half each; needs 5+ random battles). Server-wide expected values
aren't in the public API, so they aren't used. Filters: class, tier range, nation, tech tree / premium / special,
min/max battles. Odds: equal, worse ships likelier, fewer battles likelier, or longer unplayed likelier.
**No repeats** skips ships already picked this session (NEW SESSION clears it).

**Data.** Ship records come from the latest stats snapshot in `data/razorwave.duckdb` (daily job,
`wows session-start/end`, or the control panel's **REFRESH + NEW STATS** before a stream). Ship pictures are stored
once in `wg_ship_images` (`python -m selector sync-images`, also done on first run).

**Event log.** Every spin, result, lock, preset change and refresh goes to `data/selector/logs/events-*.jsonl` in
the chaos engine's format (`ts`, `t`, `type`, plus `"tool": "selector"`; types start with `ship_`) for the editing
helpers (brief 07).


## Content strategy briefing

From the repository root, generate an offline, interactive snapshot.

```bash
uv run python -m analytics demo
uv run python -m dashboard.brief --demo
```

Open `data/strategy-demo.html` in your browser. The first command recreates the synthetic
database. For your own channel use `uv run python -m dashboard.brief` after an analytics
refresh. This reads the configured database and writes `strategy.html` alongside it.
Re-run to update the figures. Keep the file private as it embeds channel analytics.
The offline export is independent of Studio's embedded Analytics reports.

The briefing compares adjacent complete 7, 28 or 90 day periods. The period selector
affects the channel chart. Opportunities use the most recent year of public uploads,
benchmarking each against the other public videos of its game, format and content type
with all 28 launch days reported. Sparse reporting can therefore exclude some videos.
The opening review prompt requires lifetime retention within five seconds of 0:30
at least eight percentage points below the median of three or more comparable uploads.

Planner entries and dismissals use browser storage, separate for demo and real data.
Storage for local files varies by browser and path. Export your plan before moving
devices, renaming the file or clearing browser data. The text export is for reference.
