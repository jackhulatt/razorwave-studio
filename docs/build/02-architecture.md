# 02: Architecture

## One app
- **One process, one launcher, one port, run as admin** (Jack agreed; needed for chaos key blocking). Default port **8765** (the chaos port), so Jack's existing chaos OBS sources keep working during migration
- New package (default name `live/`, confirm with Jack) with `python -m live run` and `start_live.bat` (self-elevating, like `start_chaos.bat`)
- Modules inside it:
  - **chaos**: the existing engine, reused as a library (don't rewrite it). Its effects become the PC-enforced half of the handicap deck
  - **selector**: the existing selector, reused as a library; its server is retired once the app serves its pages and hotkeys
  - **session / battle loop** (`04-battle-loop-and-content.md`)
  - **modes**: bingo, gauntlet, chat_vs_me, each a small module implementing a common interface (below)
  - **audience**: chat input, commands, votes, sabotage meter, fallbacks (reuses `chaos/chat.py`, `chaos/vote.py`)
  - **content**: loads objectives, handicap deck, mode rules from editable files
  - **chatbingo bridge** (later): pushes game state to the VPS service
  - **event log**: one shared log (`data/live/logs/events-*.jsonl`) in the existing format with a `tool`/`mode` field

## Mode interface (suggested)
Each mode provides: setup options (form schema for the dashboard), `start(session)`, battle hooks (`before_battle`, `after_battle(result)`), actions it accepts (tick square, pass stage, play card…), a state snapshot for overlays, scoring, an "is finished" check and a summary for the end screen. Modes never touch input hooks directly; they ask the chaos module to apply effects.

## State
- **Server-side state is the single source of truth** (in memory + persisted to `data/live/state.json` or a small SQLite file after every change), so the dashboard and all overlays stay in sync and a crash/restart resumes the game exactly where it was
- Never keep game state only in browser storage (OBS browser sources can lose it)
- Pages get state over SSE from the existing `streamui` hub; actions are POSTs with the existing `X-Chaos`-style anti-CSRF header (rename if useful)
- History: finished games are saved (mode, settings, board, results, score, timeline) for leaderboards ("best Gauntlet stage", "highest bingo score") and for the edit

## Migration plan (don't break live tools)
1. New app hosts the chaos engine and selector behind the new dashboard, keeping the old pages' URLs working (or redirects) so OBS needn't change on day one
2. Jack streams with the new app for a while; old launchers stay as fallback
3. When Jack confirms, remove the old servers/launchers (keep the libraries)

## Config and secrets
- Existing `.env` keys stay (`WG_API_KEY`, `STREAMERBOT_PASSWORD`, …). New ones documented in `.env.example`
- Editable content lives in the repo (`live/content/*.toml`); user overrides and saved state in `data/live/` (git-ignored)

## Testing
- Unit tests for every mode's rules (generation, scoring, line detection, stage logic, meter economics), the battle loop, persistence/restore, content validation
- Server tests for routes and SSE
- No real input hooks or network in tests (existing tests show the pattern)
- A headless render check of each page at 2560×1440 and 1920×1080 (the earlier briefs used headless Chrome screenshots)
