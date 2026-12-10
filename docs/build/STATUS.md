# Status

Update this at the end of every working session: date, milestone, what's done, what's left, decisions made (also copy decisions into `10-open-questions.md`), anything Jack needs to do.

## 10 Dec 2026: replay spike done (planning chat; recorded by Claude Code)
- Findings in `11-replays.md` (client 15.11, five randoms). Live reading works: `temp.wowsreplay` can be polled during a battle (within about 2 s); damage, kills and spotting match the results within 1 point. The post-battle results (ribbons, citadels, XP, winner) are only in the finished replay, and only if Jack stays to the end
- Q18 and Q33 answered (folder is `replays/<version>/`). Plan updated: step 2 now moves the spike scripts into `live/replays/`; new step 2b is a live battle feed for bingo suggestions (suggested, never ticked by itself)
- `wows-defs/` added to `.gitignore` (Wargaming's extracted files; the repo is public)
- **Jack to do:** get the spike scripts into the repo folder (they're only in the cloud workspace); delete `replays/_live_test*` (about 270 MB) from the game folder when done with them

## 9 Dec 2026: ship rule, shared between-battles screen, stream layout planned (Claude Code, on `live-m1-shell`, not committed)
- Flat card is the default widget style (Jack's choice). Between-battles text made much bigger (nothing under 30px at 2560) and ships split over lines
- Between battles: the "no rules, just playing" line is gone. The info panel is shared by every mode; the second panel is chosen by the mode (battles now, the Bingo board in M2)
- **Ship rule at New game** (any mode): My pick / Spin every battle (lock clears at End battle) / Spin once, keep the ship, plus a ship pool (selector preset, applied only at game start). My pick ignores the selector and adds a Ship field to the result form; ships can also be typed or corrected in the battles table. If the selector isn't running or the pool is missing, the game still starts, with a notice
- Tests: 28 in `tests/test_live.py` (a fake selector stands in for the real one). **The real selector path (preset and clear) is unverified until Windows**
- Stream layout planned in `12-stream-layout.md` (facecam frame, chat, alerts, chaos HUD slots, scenes); questions 24–29 for Jack
- Jack's overlay principle recorded as rule 2b in `00-context.md` (supplementary, facts only, no commentary or placeholder text). Applied to the between-battles screen and the widget; the stream layout plan follows it. Q30 (existing joke lines) and Q31 (full screen vs panels over the port) added
- Q30 and Q31 answered: ship-card joke lines removed (chaos cover lines kept). **Between battles is now two flat panels over the port** on a transparent page: info (game, battle count, next ship, score) and the mode's panel (latest ten battles in free play; nothing is drawn for battles not played yet). Positions are saved settings (`layout.intermission.info` / `.panel`) and dragged in `/preview` ("Move widget and panels", then "Use this spot on stream"); older settings files get the defaults. The default spots are guesses in the side margins: no port screenshot here yet. Tests: 157 pass, ruff clean. The ship card change is unverified until Windows (no selector data on the Mac)
- **OBS scene switching (Q32 answered):** `live/obs.py` talks to OBS's WebSocket (v5). Start battle → in-battle scene; End battle / Cancel → between-battles scene. Dashboard Settings → OBS scenes: on/off (off by default), Check OBS (lists scenes), two scene pickers, Switch now, host/port. Password only in `.env` (`OBS_WEBSOCKET_PASSWORD`, now loaded for headless too). A failed switch is one dashboard notice and never stops the game. Tested against a fake OBS server (auth, wrong password, unknown scene, OBS not running); **unverified against real OBS until Windows**
- **Between battles option:** Panels / Ship selector only / Nothing (Game tab; saved in the game, carries over to the next one). Tests: 166 pass, ruff clean
- **Jack to do (OBS):** Tools → WebSocket Server Settings → Enable; put the password in `.env`; make an in-battle and a between-battles scene; Settings → OBS scenes → Check OBS, pick both, switch on
- **Jack to do:** on Windows, start a game with Spin every battle and a pool, and check that the pool is set and the lock clears at each End battle; answer 24–29. **OBS: the between-battles scene now needs the game capture under `/intermission`** (it no longer covers the screen). Put a `port_*.png` in `data/live/preview/` and drag the two panels clear of the port's menus

## 9 Dec 2026: replays planned (Claude Code)
- Jack asked for the app to read the WoWS replays folder (win/loss, damage, stats, achievements) and confirmed reading replays is allowed (read-only; recorded in `10-open-questions.md` and noted in `00-context.md`)
- Plan in `11-replays.md`, new milestone **M1b** (`live-m1b-replays`) after M1 merges and before M2. Questions 18–23 added
- **Jack to do:** switch replay recording on if it isn't, and copy a few replays (win, loss, sunk, co-op or ranked) into `data/live/replays/` for the spike (step 0)
- No code yet

## 9 Dec 2026: M1 shell built (Claude Code, branch `live-m1-shell`, not committed yet)
- New package `live/` (one app on port 8765): `python -m live run` (Windows, admin) or `start_live.bat`; `python -m live run --headless` for pages only; `python -m live check` checks the content files
  - Dashboard at `/`: start/end battle, result form (opens itself after End battle), battle table with editable results and notes, mark a moment, new game / end game (old game goes to History), chaos state + kill switch; the chaos and selector control pages are embedded as tabs (`/control` and `/selector` redirect there)
  - `/overlay` (2560×1440 browser source): chaos HUD + ship banner + the mode widget (top-left by default, movable). `/intermission`: flat between-battles panels over the port (since 9 Dec: info panel + battles list, W/L/D and next ship; spin and ship card included). `/masks` unchanged
  - `/preview`: the overlay and intermission over a screenshot (or a grid) with fake data: five scenarios, "play 10 battles", synthwave/flat toggle, 1440p/1080p, rough HUD zones, drag the widget and save its spot. Never touches the real game, chaos or files
  - One multiplexed `/feed` per page (iframes share their parent's), so OBS's browser sources stay inside the 6-connection limit
  - Game state saved to `data/live/state.json` after every change (atomic); after a restart the game comes back but chaos always starts in READY; a corrupt file is moved aside with a notice. Finished games in `data/live/history/`
  - Hotkeys added to the chaos map: Ctrl+Alt+F1 start battle, F2 end battle, F3 mark, F5 ship spin, F6 lock ship; F12 kill still clears instantly in the hook
  - Selector runs in its own thread; if it can't start (no account, no database) the dashboard says so and everything else carries on
  - Free play is the only mode so far (Bingo, Gauntlet, Chat vs Me are M2+)
- Content: 39 objectives (target 50–75 before bingo goes live; every pool already fills a 25-square card), 25 handicap cards; widget default moved to top-left (Q3 updated) because the kill feed uses the right-hand strip
- Additive changes only to existing tools: `SelectorApp` takes an optional hub/log/quiet; `streamui` serves `/flat.css` and Inter. `start_chaos.bat`, `start_selector.bat`, `python -m chaos`, `python -m selector` unchanged
- Tests: `tests/test_live.py` (23 tests); `uv run pytest` 150 passed, ruff clean. Pages checked in a browser at 2560×1440 and 1920×1080; Inter and Anton load
- **Jack to do:** test on Windows with `start_live.bat --dry-run` first; repoint OBS: in-battle source → `http://localhost:8765/overlay` (2560×1440; it includes the ship banner, so remove the separate banner source), between-battles → `/intermission`, Game Capture covers stay `/masks`; drop full-res screenshots (`battle_*.png`, `port_*.png`) in `data/live/preview/`; pick synthwave or flat in preview
- Found in preview: the chaos status strip (existing chaos overlay, unchanged) sits over the team chat area (left, y ≈ 950–1020). Not moved yet; Jack to decide
- Next: Jack's Windows test, then merge M1; then M2 (Bingo)

## 9 Dec 2026: M0 (Claude Code)
- Read the pack and the code; baseline `uv run pytest` 127 passed, ruff clean
- Went through the M1/M2 open questions with Jack; answers in `10-open-questions.md` (name `live`; `/` = dashboard, Jack repoints OBS to `/overlay` and the selector sources to 8765; Ctrl+Alt+F1/F2/F3; HUD style and tick style decided in preview; widgets movable; ship pool = preset at setup)
- Pending from Jack: full-res 1440p battle + port screenshots in `data/live/preview/`; paper test results (before M2)
- Next: M1 plan presented to Jack; waiting for his go-ahead before writing code (branch `live-m1-shell`)

## 8 Dec 2026: pack written (planning chat)
- Plan only; no code for this build yet
- Repo `main` at 926b34d: chaos engine and ship selector merged and in use on stream; analytics VPS work on branch `brief-06-analytics-upkeep` (PR #1, unmerged)
- Jack is playing paper bingo tests with the cards in `reference/`
- Next: M0 (agree open questions with Jack), then M1
