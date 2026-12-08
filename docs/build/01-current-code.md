# 01: What already exists

Read the code itself before changing it; this is a map, not a substitute. State as of 8 Dec 2026 (`main` at 926b34d).

## `chaos/`: chaos engine (live on stream since 5 Dec)
- Runs elevated (`start_chaos.bat` self-elevates). Server on **localhost:8765**
- `profiles/wows.toml`: **19 effects** with key bindings, durations, weights, cooldowns, exclusions, captions. Driving (NO BRAKES, CRUISE CONTROL, LEFT/RIGHT TURNS ONLY), weapons/controls (NO ZOOM, AMMO LOCK, NO TORPEDOES, NO TARGET LOCK, NO FREE CAM, HOLD FIRE, NO CONSUMABLES), screen (NO MINIMAP, NO CROSSHAIR, TUNNEL VISION, LETTERBOX, HALF BLIND, NO SCOREBOARD, NO HUD), gag (TECHNICAL DIFFICULTIES)
- `engine.py`: registry, stacking, cooldowns, exclusions, auto-expiry, kill, pulses, `pick_options(k)`, `add_listener` / `register_effect` hooks, `activate(force=True)` for manual fires
- `triggers.py` (random timer, reel), `vote.py` (1/2/3 ballots, min voters → weighted pick, else random), `chat.py` (Streamer.bot client: subscribes to Twitch.ChatMessage + YouTube.Message, posts via the bot account)
- `controller.py`: session READY → running ⇄ paused → stopped; random/chat mode; announcements; settings
- `settings.py`: validated live settings saved in `data/chaos/settings.json`; pace presets light/steady/chaotic
- `inputs.py` / `win32.py`: low-level keyboard/mouse hooks (ctypes), kill switch in the hook thread, watchdog, focus check (`worldofwarships64.exe`)
- `screen.py`: Tk click-through cover windows (branded panels), calibration of regions (`data/chaos/regions.json`)
- `web/`: `overlay.html` (HUD positioned around the WoWS battle HUD at 1440p; effects block left over team chat, reel/votes/toasts top centre), `masks.html` (cover mirror for OBS, since Game Capture can't see the Tk covers), `control.html`
- Hotkeys: Ctrl+Alt+F7 session, F8 mode, F9 roll, F10 timer, F11 dry run, **F12 kill switch**
- Event log: `data/chaos/logs/events-*.jsonl`, each line has `ts` (ISO with offset) and `t` (seconds since session start)
- `STARTUP.md`: Jack's go-live checklist

## `selector/`: ship selector (merged)
- Server on **localhost:8766** (no admin). `start_selector.bat`
- Owned ships via Wargaming ID sign-in (`ships/stats?in_garage=1`), falling back to a cached list, then public stats; `data/selector/owned.toml` add/remove overrides
- Ratings vs Jack's own class/tier averages; filters (class, tier, nation, type, battles); presets in `selector/presets.toml` (any, worst, comfort, least played, dusty, never won in, recently played, tier X) with odds modes; no repeats per session
- Pages: `/selector` control, OBS `/spin` (wheel or slot reel), `/card` (ship card), `/banner`
- Hotkeys: Ctrl+Alt+F5 spin/reroll, Ctrl+Alt+F6 lock in
- Event log: `data/selector/logs/`, same format plus `"tool": "selector"`

## `streamui/`: shared UI layer
- `web/theme.css` (synthwave tokens + Anton), `web/stage.js` (scale-to-source), `web/sounds.js` (Web Audio synth sounds), `web/fonts/Anton-Regular.ttf`, `hub.py` (OverlayHub + SSE push to pages), `static.py`
- Both chaos and selector already use it

## `wows/`: Wargaming API module (merged)
- EU API client, `wg_` tables in `data/razorwave.duckdb`: encyclopedia, ship profiles, Jack's per-ship stats snapshots, sessions. CLI `python -m wows ship NAME | session-start | session-end | session-diff`
- Only running totals for random battles; no per-battle data (replay parsing is future work). Achievement counts may allow auto-suggesting bingo squares later (update delay after a battle is unknown)

## `analytics/` + `dashboard/`: YouTube analytics pipeline
- Not part of this build. Branch `brief-06-analytics-upkeep` (PR #1, unmerged) moves the main DB and daily job to the VPS (`docs/DEPLOY.md`, `scripts/vps.ps1`). The local stream tools keep using the local `data/razorwave.duckdb`

## Things to be careful with
- Port 8765 (chaos) and 8766 (selector) are what Jack's OBS sources point at today
- Chaos must run as admin; the selector doesn't need to
- Jack's OBS layout and chaos regions are calibrated for 2560×1440 with the default WoWS HUD scale
