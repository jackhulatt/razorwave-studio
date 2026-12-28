# 11: Reading replays (milestone M1b)

Jack asked (9 Dec 2026) for the app to read the WoWS `replays` folder and pick up information about each battle: win/loss, damage, stats, achievements. Jack confirmed that reading replay files is allowed (see `10-open-questions.md`, "Replays"). This file is the plan. The spike (step 0) is done; nothing is built in the app yet.

## What the replays folder gives us (confirmed 9–10 Dec 2026, client 15.11 build 13699633)

Tested on five randoms: two Latouche-Tréville replays, and Thor, Vampire II and Indiana captured live. The spike scripts (`header.py`, `decrypt.py`, `packets.py`, `defs.py`, `walk.py`, `props.py`, `extract.py`) are in the planning chat's cloud workspace, **not in the repo yet**.

### Files
- Everything lives in a **per-version subfolder**: `replays/15.11.0.0/`. The watcher must follow the newest version folder (it changes every patch)
- `tempArenaInfo.json`: written at battle start; identical to the finished replay's header JSON
- `temp.wowsreplay`: the battle **as it happens**, as a plain packet stream (no header, no encryption, no compression). Readable while the game runs (no lock). Grows by about 75–140 KB every 15 s in 4 KB chunks; the last packet is usually cut off, so parse whole packets only and carry on from the last complete offset. The newest packet's battle clock was within about ±1 s of real time in all three battles
- Battle end: `temp.wowsreplay` is truncated to 0 bytes and the finished `.wowsreplay` appears straight away
- Finished `.wowsreplay`: magic `0x11343212`, three length-prefixed blocks (JSON header, empty, arena id), u32 decompressed size, u32 compressed size, then the packet stream: Blowfish ECB with the public community key, each 8-byte block XORed with the previous plain block, then zlib
- Packets: u32 size, u32 type, f32 clock, payload. EntityCreate in 15.11: state length at byte 38, state from byte 42

### Definitions (needed to decode method calls)
- Jack extracts the game's `.def` files and `content/GameParams.data` with the wows-toolkit GUI (Resource Unpacker) into `wows-defs/res/`, **again after every patch**. These are Wargaming's files: `wows-defs/` is git-ignored and must never be committed
- Our own decoder reads the `.def` XML as data; no third-party code runs. Gotcha: client methods are sorted by payload size, and variable-length methods sort as `0xFFFF + VariableLengthHeaderSize`
- With the 15.11 defs about 20,000–25,000 method calls per battle decode cleanly. Only `Vehicle.receiveGunSyncRotations` (turret rotations, not needed) leaves stray bytes
- Field labels for the results packet come from padtrack/wows-constants (data only, exact build match)

### What's in it
| Data | Where | Live? | Checked |
|---|---|---|---|
| Map, mode, date, version, own ship, 24-player roster (name, account id, ship id, relation 0 self / 1 ally / 2 enemy) | header JSON / `tempArenaInfo.json` | yes, at start | yes |
| Damage dealt, spotting, potential (running totals) | `Avatar.receiveDamageStat` (pickle; key (weapon, category) → [hits, damage]; category 0 dealt, 2 spotting, 3 potential) | yes | within 1 point of results in all 5 battles |
| Damage received, per hit, with attacker | `Vehicle.receiveDamagesOnShip` | yes | sums exact. Dealt via this route is incomplete (render range only), so not used for dealt |
| Kill feed (victim, killer, reason) | `Avatar.receiveVehicleDeath`; reasons in wows-constants (2 secondaries, 17 fire, …) | yes | Jack's kills = results `ships_killed` |
| Health, alive, fires, spotted, speed, weapon; battle clock; caps | property updates | yes | own HP at the end: see "Known gaps" |
| Chat, achievements, consumables, shells/torpedoes fired, planes, cap/victory points | Avatar/Vehicle methods | yes | counts matched the finished replay |
| Positions | `0x0A` packets (nearby ships); `Avatar.updateMinimapVisionInfo` (all ships, packing not decoded) | yes | partly |
| Post-battle results: 550 fields per player (damage by weapon, kills, all ribbons incl. citadels, spotting, potential, received by type, caps, XP, distance, remaining HP, per-victim), winner, win type, duration, **Jack's private economics** | packet `0x22` | **no**: finished replay only, and only if Jack stays in the battle to the end | exact build match |

The last live snapshot (4–5 s before the end) matched the finished replay in all three live battles (kills, chat, consumables, damage within 1). So **in-battle triggers can poll every 1–2 s and react within about 2 s**.

### Known gaps
- No live source for ribbons/citadels found yet (results have them)
- `playersStates` (player ↔ entity map) and the minimap packing not decoded yet. Vehicle creation already gives team, owner and ship id
- Ship id → name: from `GameParams.data` (zlib + pickle) or the WG encyclopedia
- Own HP at the end matches `remained_hp` in three battles but not in two survived ones (Thor 28,562 vs 25,054; Indiana 24,731 vs 23,654). Cause unknown. Use results `remained_hp` for anything shown; live HP only for approximate "under X%" triggers
- Winner when results are missing (Jack left early): not in the replay. It comes from Wargaming's stats instead (below)

### Results that come late (built 28 December 2026)
`live/replays/late.py`. When Jack leaves early the replay stops before the game writes who won.
- As a random battle starts, the app reads his public stats for that ship (`ships/stats`, no sign-in), and again every 30 s after he
  leaves until they change. The difference is the result. After 30 minutes it stops, and Jack fills it in
- Wargaming's `last_battle_time` is the battle's start: 27–43 s after the app's in nine ships on 27 December. That tells battles in
  the same ship apart. Two that finish between readings only count when both went the same way
- Sunk comes from the replay. If he left afloat, survived comes from the stats too
- A battle whose replay has the result saves itself. What Jack enters always stays, and he can still change anything in the table

### Upgrades and captain skills (built 28 December 2026)
`live/replays/build.py`, for `!build`. Only Jack's own ship is read, never other players'.
- As a battle starts, the app reads the first 1 MB of `temp.wowsreplay` every 2 s until his ship is in it (3 minutes at most). In
  his replays it's in the first 40 KB
- `Vehicle.shipConfig`: u32s with a count and list of modules, a list that has always been empty, then each upgrade slot: the one
  fitted, how many fit there, and which. If the ship is another one, or an upgrade isn't among its choices, nothing is used
- `Vehicle.crewModifiersCompactParams.learnedSkills`: a list per kind of ship, in the order carrier, battleship, cruiser,
  destroyer, other, submarine
- Names come from Wargaming (`encyclopedia/consumables`, `encyclopedia/crewskills`), kept in `data/live/ship-build-names.json`
  and asked for again when a patch brings a new one
- Like results, it needs the game definitions extracted again after a patch. Until then `!build` has no build for that battle

## Rules for this feature
- **Read-only.** Never write, rename, move, delete or lock anything in the game folder. Open for reading, read, close at once (each poll); never hold a file open between polls. `temp.wowsreplay` and `tempArenaInfo.json` are read while the game writes them (Jack's tests, 9–10 Dec: no lock, no effect on the game). Finished replays: wait until the size stops changing
- **No mods, no game memory, no input.** Only files the game has already written to disk
- **Suggest, don't decide.** Parsed results fill in the result form, which Jack still confirms. A parser bug must never quietly settle a bingo square, a Gauntlet stage or a score ("no prizes decided by chance" also means "nothing decided by a glitch")
- **Works without replays.** If replays are off, the folder is missing or a file can't be read, the battle loop works exactly as in M1 (hotkeys and the form), with a plain notice on the dashboard
- **Pickles never run code.** `receiveDamageStat`, `playersStates` and `GameParams.data` are Python pickles: decode them only with a restricted unpickler that refuses every class (stubs only for the known harmless ones, such as `CamouflageInfo`)
- **Private things stay private.** Jack's economics (credits, XP) and other players' chat text are never shown on stream
- **Other players' names stay private.** Replays contain everyone's names. Don't show them on stream overlays, and never commit real replays (the repo is public). Real files live in `data/live/replays/` (git-ignored); tests use synthetic headers

## Plan

### Step 0: spike: **done** (9–10 Dec 2026, planning chat; findings above)
Decided there: our own decoder from the `.def` files instead of a third-party parser. Left from step 0: move the spike scripts into the repo (below, step 2).

<details><summary>Original step 0 plan</summary>

- Jack switches replay recording on (off by default in WoWS) and copies a few recent replays into `data/live/replays/`: a win, a loss, a game where he was sunk, and if possible a co-op or ranked battle
- Jack confirms his replays folder path, and whether `tempArenaInfo.json` appears there during a battle
- Read the headers; list exactly which fields exist (ship id, map, mode, player id, version, date)
- Try the existing open-source WoWS replay parsers on the files. Choose one by:
  - what it reads correctly from the current game version (win/loss, damage, kills at least)
  - how quickly it gets updated after patches
  - licence
  - whether it can run as a separate process (so a crash or hang can't take the app down)
- Write the findings into this file (replace the table above with what was confirmed) before step 1

</details>

### Step 1: folder watcher and automatic battle start/end (header only): **built** (11 Dec 2026), to test on Windows
- As built: the ship comes from the selector's ship list by ship id (the full card), else the name in the file. The battle ends on the new finished replay once its size stops changing, or 10 s after `tempArenaInfo.json` goes without one (the replay is then named on the battle when it turns up). An arena file older than 25 min at startup is ignored. Battles of unticked types are left alone, with a note on Settings → Replays
- New `live/replays/` package: `watcher.py` (polls the newest version subfolder once a second; no new dependency), `header.py` (reads `tempArenaInfo.json` and replay headers), the decoder (step 2)
- Settings (dashboard Settings tab): replays folder (auto-detect common install paths, else typed in), "start and end battles automatically" (on/off, on by default; Q19), which battle types count (default: random and ranked; co-op, training and events off; Q20)
- `tempArenaInfo.json` appears and the phase is between battles → start the battle with the ship filled in (ship id → name from the `wows` encyclopedia tables, falling back to the name in the file)
- If a ship was locked in the selector and the game shows a different one: dashboard notice ("Locked Gearing, but you're in Shimakaze"), no blocking
- `temp.wowsreplay` truncated to 0 / `tempArenaInfo.json` removed, and a new matching `.wowsreplay` appears → end the battle and open the result form. The battle stores the replay's file name, map and mode
- Hotkeys and buttons keep working alongside; whichever comes first wins, and the other is ignored (no double starts)
- Restart mid-battle: if `tempArenaInfo.json` exists at startup and the saved game is in a battle, carry on; old replays (from before the app started) are never treated as new battles
- `python -m live replay FILE` prints everything read from one file (for the spike, and for checking after a patch)

### Step 2: results from the replay (best effort): **built** (11 Dec 2026), to test on Windows
As built:
- `live/replays/`: `stream.py` (read and decrypt: Blowfish from `cryptography`, already a dependency, so no `pycryptodome`), `defs.py` (the game's `.def` files), `results.py` (the packet walk and a pickle reader that refuses anything but plain data), `reader.py` (runs it in a child process, 60 s limit). The spike scripts were the reference; they aren't in the repo
- No wows-constants file needed: the result comes from `BattleLogic.battleResult` (winner team against Jack's ship's team, -1 a draw) and damage/spotting from `Avatar.receiveDamageStat`, both in the `.def` files. Checked on Jack's six newest replays: spotting matches the game's results exactly, damage within 2
- `battle["replay"] = {outcome, survived, damage, kills, spotting, finished}`, on the battle with that replay file (current, or already saved). The form fills in what Jack hasn't picked yet and says "Filled in from the replay: check and save"; nothing is saved without him. The battles table has a "From replay" column, red if it differs from the saved result
- Settings → Replays → Game definitions (empty: `wows-defs/res` in the repo). Failures (no defs, new game version, damaged file, timeout) → a note on Settings → Replays and the form as in M1
- `python -m live replay FILE --results` prints what's read
- Q22 changed (Jack, 10–11 Dec): the Tonight panel shows damage · kills · spotting, and a "Last battle" card is planned (`13-overlay-panels.md`). Still nothing about other players

Original plan:
- Move the spike scripts into `live/replays/` (decrypt, packets, defs, results) with tests on synthetic packets. Defs folder is a setting (default `wows-defs/res/`); if it's missing or from another game version, only the header works
- After the battle ends, decode the new replay in a separate process with a timeout
- Fill in the result form: win/loss/draw and survived, plus a read-only stats line: **damage, kills, spotting** (Q21; citadels and ribbons stay in the stored data, not on the form). Results packet missing (Jack left early): damage and kills from the battle's own events, win/loss left for Jack. Fields filled from the replay are marked "from replay"; Jack can change any of them before saving
- Stats are stored on the battle (`battle["replay"]`) and kept in History. The dashboard battle table gets damage and kills columns
- Parser fails, times out or doesn't know the game version → the form opens empty as in M1, with a notice "Couldn't read results from this replay (game version X)". Header data still works
- Overlay and intermission: **nothing from replays on stream** (Q22). The data feeds bingo and other mode logic

### Step 2c: potential damage, assists and captures (Jack, 11 Dec 2026): planned
- Read **potential damage** (damage aimed at Jack's ship), **assists** (the "Assisted in destruction" ribbon) and **captures** ("Captured" plus "Assisted in capture" ribbons, shown as one number), stored in `battle["replay"]` beside damage, kills and spotting
- Tonight panel, stats page, second line: "28k spotting · 1.2m potential · 2 assists · 1 cap" (the first line stays damage · kills). Four items may not fit at 720 px: shrink the text first; if it still doesn't fit, drop items from the end. Check at real size. Also in the dashboard's "From replay" column
- Where they come from: potential damage is probably a `receiveDamageStat` category, like spotting (category 2); ribbons are probably a per-ribbon method call on Jack's Avatar during the battle (so they work when he leaves early), and are in the results packet when he stays to the end. Find each on Jack's replays and check against his results screen. Jack's own numbers only, never another player's
- Same rules as step 2: a missing number is left out, never guessed; tests on synthetic packets

### Step 2b: live battle feed (new: the spike showed it works)
- While a battle runs, read `temp.wowsreplay` every 1–2 s from the last whole packet; keep a running state (damage dealt, kills with reasons, fires, own HP, consumables, achievements, battle clock)
- Feeds bingo (M2) suggestions: "Kill with secondaries", "set 3 fires" and so on light up as **suggested** squares that Jack confirms; never ticked by themselves
- Nothing from the live feed goes on stream for now (Q22); it only drives mode logic. Never anything about other players by name
- Defs missing or wrong version → no live feed, a notice, everything else as before

### Step 3: achievements via the Wargaming API: **skipped** (Q23). Achievements are in the replay if ever needed.

- At battle end, snapshot the ship's API totals; compare with a later snapshot to get medals and other counters for that battle. Random battles only; delay unknown, so it fills in later and never blocks the form
- Only if Jack wants medals on stream or for bingo suggestions; otherwise skip

## Tests
- Synthetic `tempArenaInfo.json` and replay headers (no real names) in a temp folder: start, end, ignored battle types, half-written files, files older than app start, restart mid-battle, double start (hotkey + replay)
- Parser behind an interface with a fake in tests; one test runs the real parser on `data/live/replays/*` and is skipped when that folder is empty (it always is on CI)
- The watcher never opens files for writing (test with a read-only folder)
- `/preview` gets a "battle from replay" scenario showing the "from replay" form state

## Accept when
- On Windows with replays on: Jack plays three battles without pressing start/end; each battle shows the right ship, map and result, and the form only needs a confirm
- With replays off or an unreadable file, everything works as in M1 with a clear notice
- After a game patch that breaks the parser, battles still start and end automatically, and only the stats are missing

## Branch and order
`live-m1b-replays`, after M1 is merged (it builds on the M1 battle loop and result form) and before M2, so Bingo can use the ship and result from replays from the start. Step 0 can happen as soon as Jack has replays to share.
