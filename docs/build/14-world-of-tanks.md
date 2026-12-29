# 14: World of Tanks mode

**Status:** T1 built and tried by Jack with his OBS scenes (24 December 2026). T2 built on
`codex/live-t2-tanks-battles` and seen working in his battles. T3 built on `codex/live-t3-tank-spin`, awaiting his
Windows test. T4 and T5 are still a plan. Nothing is merged.

**Goal:** Jack switches the live app between World of Warships (WoWS) and World of Tanks (WoT) from the
dashboard. The layout, look, OBS sources, chat and battle loop stay the same; the data, wording, spin
pool, replay folder and OBS scenes change.

## 1. The switch
- A **Warships / Tanks** control in the dashboard header.
- **OBS can drive it too** (Jack, 24 December): going to a Tanks scene selects Tanks, going to a Warships
  scene selects Warships. See "OBS scenes" below. The dashboard control still works without OBS.
- Locked during a battle and while a result is waiting to be saved. A scene change then is remembered and
  applied once the result is saved.
- Each game keeps its own session, so win rates never mix. The new one starts with its first battle, so
  clicking the wrong scene and going back loses nothing.
- The choice is remembered after a restart. Sessions saved before this work count as Warships.
- Every session, battle and analytics event is tagged with the game. The YouTube ship analytics must not
  pick up tanks as ships.
- In code, call it `title` (`wows` / `wot`). `game` already means a play session in `live/session.py`.

Each title supplies: its words (ship/tank, port/garage, class names), API region and player name, vehicle
data, battle watcher, results reader, stat line, chaos profile and OBS scenes. Shared code asks the title
instead of assuming Warships.

### The open game
Opening Warships or Tanks picks that game (Jack, 24 December). `live/games.py` checks Windows' list of running
programs every 2 seconds, by name only.
- Only opening or closing counts: the game that just opened, or the only one left open. If both were open before
  the app started, it keeps the last choice. A scene or the dashboard can still choose the other one afterwards.
- With automatic scene switching on, OBS moves off the other game's scene. Break and other scenes stay up.
- When the app starts, the open game beats a scene left up from last time.

### OBS scenes
Four scenes, two per game. Jack picks them on the dashboard; the app never relies on their names.

| | In battle | Between battles |
|---|---|---|
| Warships | WOWS Stream | WOWS Stream Port |
| Tanks | WOT Stream | WOT Stream Garage |

- Each scene has its own game capture. The overlay browser sources are the same ones, shared by all four.
- A scene must stay live for about 2 seconds before it changes the game, so passing through one does nothing.
- Battle start and end switch between the current game's two scenes. The app's own switches never change
  the game. Break or other scenes leave it as it is.
- Built in `live/scenes.py`, on its own read-only OBS connection, so broadcast tracking is unchanged. It runs
  when scene switching is on and each game has at least one scene of its own.
- The scene that is live when the app starts also counts.
- Events carry the game in their game ID, which ends in `-wot` for Tanks. The event format is unchanged, so the
  deployed Studio receiver accepts them.

## 2. What was checked (24 December 2026, client 2.4.2.2)
Read-only checks against Jack's install (`D:/Games/World_of_Tanks_ASIA`), 41 saved replays, three battles
watched as they happened, and the live API.

### API
- The existing application key works on `api.worldoftanks.eu` and `.asia`.
- Available: tank name, tier, class, nation, premium and pictures; per-tank battles, wins, damage, kills,
  survival and garage status (garage needs Jack's sign-in).
- **Jack's Tanks install is on ASIA; the app is set to EU for Warships.** Region, player name and sign-in
  token are stored per title.
- `tanks/stats` has no last-played date (`last_battle_time` is rejected). "Dusty" and "Recently played"
  use dates from the replays folder, or are hidden for Tanks.

### Battle start and end
There is no `tempArenaInfo.json`. `game.log` in the install folder gives:

| Log text | Meaning |
|---|---|
| `client Avatar.init` | Entered a battle |
| `Loading space: spaces/<map>` | The map. The garage also loads a space, so only count it after `Avatar.init` |
| `log battle loading finished` | Loaded in |
| `Avatar.leaveArena` | Left the battle |

- Backup signal: `replays/temp.wotreplay` is 0 bytes in the garage and grows during a battle.
- Watched battle: entered 15:31:42, left 15:47:28, finished replay with results at 15:47:30.
- The log is large and noisy and contains other players' names. Read only new lines, match only the texts
  above, and never copy raw lines into our logs.

### The tank, during the battle
The opening of the temporary replay lists every tank nearby, each with the marker `01 02 81 00 00 85 82 07`
followed by its ID (4 bytes, little-endian). So the marker alone isn't enough: Jack's own record is the one
that follows his name. His name is also at byte 155 (a length byte, then the text). Checked on all 46 saved
replays by unpacking them: his name came at most 347 bytes before the right marker, the next other tank was
over 1,600 bytes away, and the right tank was found every time. The app:
- searches the first 64 KB for his name, then for a marker within 420 bytes;
- accepts an ID only if there is exactly one answer and it is a real tank in the encyclopaedia;
- otherwise shows "In battle", and the map if it knows its name;
- lets the finished replay correct the tank, but never a name Jack typed.

Other players' names in that file are never read out or kept.

### Map names
The log only gives a code (`128_last_frontier_v` is Outpost) and the API returned no maps. The app learns names
from the saved replays' headers. A map not played before has no name until its replay is saved.

### Results
Finished `.wotreplay` files hold two plain JSON blocks: the header (tank, map, date) and the results. No
packet decoding and no game definitions are needed. All 41 saved replays had results.

**Leaving early:** results arrive only when that battle ends, by which time Jack may be in another one. On
24 December he left at 00:39, started the next battle at 00:41, and the first result arrived at 00:49, after
the second battle's. The watcher must keep waiting for unfinished replays and match each result to its own
battle by tank and start time, never to "the latest battle". The replay's start time is about 10 seconds
after the log's.

## 3. Stats shown
Same two-line style as Warships.

| Where | Stat | Replay field |
|---|---|---|
| Big line | Damage | `damageDealt` |
| Big line | Kills | `kills` |
| Underneath | Assistance | `damageAssistedRadio` + `damageAssistedTrack` + `damageAssistedStun` |
| Underneath | Blocked | `damageBlockedByArmor` |
| Underneath | Spotted (number of tanks) | `spotted` |
| Underneath | Base XP | `originalXP` (not `xp`, which includes boosters and events) |
| Badge | Mastery: 3rd, 2nd, 1st Class, Ace Tanker | `markOfMastery` 1 to 4 |

- Zeros on the second line are hidden. Damage and kills always show.
- Win, loss or draw: `common.winnerTeam` against Jack's team (0 is a draw). Survived: `deathReason` is -1.
- Example, Outpost in the FV4602 Victorious: 3,058 damage · 0 kills / 55 assistance · 1,530 blocked ·
  1 spotted · 410 base XP.
- Rotating cards: tonight's damage, assistance and blocked; best battle; share of team damage
  (`percentFromTotalTeamDamage`).
- Left out as clutter: hit and penetration rates, damage received, capture points.

These appear after the battle, not live during it. Only Jack's own numbers are kept.

## 4. Milestones
One branch each, tested by Jack on Windows before merging.

### T1: the switch
Move the Warships-specific parts behind a title. Add the header control, OBS scene detection, per-title
settings and tagging.
- **Accept when:** Warships behaves exactly as before with all existing tests passing; the game follows the
  OBS scene and the dashboard; each game keeps its own session; a change mid-battle waits for the result; the
  choice survives a restart.

### T2: Tanks battles
Log watcher, tank ID, results reader, stat line, Tonight list, most played, maps and classes. Chaos is off
in Tanks mode. This is enough to stream with.
- **Accept when:** a full battle starts, names the tank, ends and fills in without a key press; leaving early
  and starting another battle puts both results on the right rows; hotkeys still work if the log can't be read.
- The battle overlay was checked against Jack's recorded Tanks HUD at 2560×1440. `TITLE_SPOTS` in
  `live/layout.py` puts the widget at 470, 8 (between the team list and the score bar) and viewer chat at 8, 446,
  straight under the team list. Chat fills from the top in Tanks. Warships is unchanged.

**Built:** `live/tanks/` (`replay.py`, `watcher.py`, `vehicles.py`, `stats.py`) and `_tank_*` in `live/app.py`.
- A result is saved by itself in Tanks. It fills in only what Jack hasn't. A note being typed is kept.
- Results find their battle by replay file, then by start time (within 45 s, or 120 s if it was started by hand).
  They reach a saved row, a finished game and a game already in History.
- Moving to a Warships scene doesn't wait for a late result.
- Non-random battles are removed once their replay says so; the log doesn't give the type at the start.
- A Tanks battle played while the app is on Warships isn't counted.
- Broadcast events keep the deployed format: result, damage and kills are sent. Assistance, blocked, spotted,
  base XP and mastery stay on this PC until the receiver is extended.

### T3: tank spin
Tank data, garage sign-in for ASIA, tank card and presets (light, medium, heavy, tank destroyer, SPG).
- **Built** (24 December): `live/tanks/spin.py` puts the garage into the existing selector (`selector/`), so the
  spin, presets, filters, hotkeys and card are the same code for both games. Each title has its own selector;
  the pages see the one for the game being played (`SharedModule` in `live/feed.py`).
- Garage: `account/info` with `extra=private.garage`, which should include tanks never played. It needs Jack's sign-in on
  ASIA (`secrets/wot_token.json`). Without it the spin uses every tank he has battles in, and says so.
- Player name: `RazorwaveTV`, or `WOT_NICKNAME` in `.env`. Stats, presets and hand fixes are in `data/selector-wot/`.
- Pictures: Wargaming's public ones are 160x100, too small for the card. The 600x450 ones come out of the
  installed game's `res/packages/gui*.pkg` (zip files, read-only); all 1,052 tanks on the list had one.
- The card shows average kills in place of "Last played". There is no Dusty pool, and Recently played goes by the
  saved replays. Tier XI is written "XI".
- Goal filters (`add_goals`): Wargaming doesn't publish what is researched, so a tank counts as unlocked when it's
  in the garage or has ever been played. They follow the grind targets and tonight's battles without a refresh.
- The locked tank is on the battle from the start. The game's own files still win: a different tank replaces it,
  with a note on the dashboard.
- **Accept when:** the spin only offers tanks in Jack's garage and the locked tank carries into the battle.
- Check picture quality on the large card, and label tier XI properly (the ship code shows 11 as a star).

### T3b: grind cards (built 24 December, automatic since 27 December; credit targets later)
For nights without a spin, two cards take turns in the corner the tank card uses, in the same style and source.
Jack grinds several tanks at once and leaves battles early, so results land out of order. Code: `live/tanks/grinds.py`,
`grindCard` in `live/web/elements.js`. Everything is kept in `data/live/grinds.json`.

**An XP record for every tank** (27 December; Jack: "make it follow that I play", "and pin the important ones")
- Every tank he plays gets a record, premium ones too, from the game's log and replays. Nothing to set up or type.
- **It doesn't need the app to be open.** The game writes both files either way, and the app reads what it missed when it
  starts, however long it was closed. The first run goes back seven days. Battles are lost only if their replay is
  deleted before the app sees it, and the game's next exact figure puts that right.
- The XP on a tank is *known* once the game logs it, once the log shows the tank being researched (then it's zero), when
  it's the first battle in a tank he was working towards, or when Jack types it. Until then there's no bar, only what
  he has earned lately: never a guess.
- The order the files are read in makes no difference, and reading them again changes nothing.

**Current grinds** - up to four: the ones he pinned, then the tanks he played last.
- The tank he plays, the tank he's heading for, a progress bar and XP to go. "In battle" while a result is still to
  come, for at most 30 minutes. "Ready to research" once there's enough. No battles-to-go: too cramped with four rows.
- Only tanks with something left to research. One makes room when it hasn't been played for a week while others were,
  or when its next tank is researched and he has played another. Pinned ones stay. Hidden ones stay away, still counted.

**What's next** - the only tank after it that he doesn't have yet, or the one the log saw him research. With several left,
the dashboard asks, and the row shows XP so far without a bar. Each tank that leads to several has a "Going for" menu,
so Jack can change it at any time: after the KV-1S, the KV-1 can go for the KV-2 or T-150. "Has" means the log saw it researched, he has a battle
in it, or Wargaming counts battles in it.

**XP needed** - the next tank, plus the modules before it (from Wargaming's `modules_tree`), minus the ones the log saw him
research. It can't know about modules researched before that: "I have those already" leaves them out.

**Moving up** - the first battle in the next tank finishes the one before it, and a pin moves along. Undo puts the old one
back, and it then stays put. Going back to a finished tank looks for what's left after it.

**Last battle** - the last result to *arrive*, not the last battle started.
- Large tank picture, name, map, win/loss/draw, damage, kills, the larger of assistance and blocked, spotted, XP, and
  how far it moved the target.
- No bar for a premium tank, nothing left to research, or XP that isn't known yet: a bigger picture, and the XP under
  the name.

**Timing**
- A new result shows Last battle at once, for 30 seconds. Results close together queue, oldest first, 20 seconds apart. Results that
  arrive during a battle wait until it's over, because the corner is off screen.
- Then it takes turns with Current grinds (30 seconds), Best battle tonight (15), Best performer this month and Top this month (5 each):
  [the rules](16-overlay-look.md#what-the-corner-shows-between-battles), from 29 December. Before that, only grinds and Last battle.
- No cards at all: the garage card, as before.
- A spin takes the corner until its battle is over. Current grinds only shows with "My pick".
- The Tonight panel doesn't change.

**Dashboard** - a Grinds box: what's on stream, each with where its XP comes from (the game's own figure and when, or how
many battles), and Pin, Unpin and Hide. Under it, every other tank with its XP, and a form to pin a tank he hasn't
played yet. Every number can be corrected at any time, and "Work it out for me" takes that back. Battles without a
result in the replays are reported once two of Wargaming's answers agree.

**From the older file** - targets from before 27 December come along, unpinned. The old file is kept as `grinds-v1.json`.

**The Razorwave XP mod** (built 27 December, optional; Jack: "build the read-only game mod too")
- `live/tanks/mod/mod_razorwave_xp.py` runs inside the game, in the garage only. When the game says its account data is
  up to date, it saves the exact XP on every tank, everything researched and the account number to
  `mods/configs/razorwave_xp.json`. It changes nothing, sends nothing, shows nothing and does nothing in a battle.
- **Builds** (1.1.0, 28 December, for `!build`): it also saves the names of the equipment and crew skills on each tank picked
  in the garage since the game started. The build is what was fitted in the garage, so switching to a second loadout as a battle
  loads isn't seen. If reading it fails, the XP is still saved.
- The app reads that file once a second when it changes, and only if it's Jack's account (`read_garage`,
  `Grinds.in_garage`). Every tank's XP is then known, and modules researched long ago come off what's needed.
- The newest figure wins, from the mod or the log. Replays still count in between, because they arrive first. If the XP on a
  tank is the same as last time, a battle from the last two minutes stays on top of it.
- Without the mod, or if a game update breaks it, the log and replays carry on as before. It writes its name and the
  kind of error to `game.log` as `[razorwave_xp]`, and never stops the game.
- **Build:** `uv run python -m live.tanks.mod.build`. It compiles with the game's own `python27.dll` and puts the
  `.wotmod` in `data/live/mod/mods/version/`.
- **Install:** with the game closed, copy it to `mods/<game version>/`, and to `Aslain_custom_mods/mods/version/` so that
  Aslain puts it back after each update. Delete the older version from both. To remove it, delete both.
- **Rules:** nothing on Wargaming's [prohibited mods list](https://worldoftanks.eu/en/content/guide/fair-play/prohibited-mods/)
  (read 27 December) describes a mod like this; the list is about advantages in battle. It doesn't say outright that such
  mods are fine, and the Asia page and the licence agreement weren't checked.
- **Why not tomato.gg:** its API needs a paid supporter tier, and its documentation lists no XP on a tank, no research and
  no free XP.

**The game's own figure** - `game.log` has Jack's account updates (`onClientUpdate: diff`), and some hold the exact XP on
a tank (`vehTypeXP`), what was researched (`unlocks`) and results-screen bonuses (`applyAdditionalXPCount`,
`applyAdditionalWoTPlusXPCount`). Read-only; `read_update` keeps only those numbers.
- The bar takes the exact figure whenever there is one, so bonuses, research and free XP correct it. Only about half of
  the battles have one (20 of 39 on 25 December), so replays still count in between. A replay saved up to 10 seconds
  after the figure is already in it.
- A replay is saved before a results-screen bonus is used. The bonus is `subtotalXP` × (factor - 1), or × factor when it
  was the day's first win (`_bonus`). It goes on the Last battle card and its bar once.
- A module that's part of the target comes off the XP needed when it's researched. The next tank itself: "Researched",
  until his first battle in it.
- If a game update changes the wording, the bars go back to replays only.
- **Back-test, 23-25 December:** 30 of 32 changes between logged figures are explained by replays, bonuses and research.
  All five measurable bonuses match to the XP. The other two are flat 20,000 XP drops with no research logged; the
  cause isn't known, and the bar follows them.

**Checked in 60 finished battles (24 December, read-only)**
- `xp` = `factualXP` + `eventXP` in all 60. `factualXP` is base XP with premium, first-win and other normal bonuses.
- `eventXP` is a current event worth 9 to 13 times the premium-adjusted XP. It dominates the total: in the last battle
  (Type 1 Chi-He) `xp` is 10,570 and `factualXP` 2,038. The game's battle report shows 10,570 for it (Jack, 24 December).
- **Decided (Jack): bars use `xp`, the total after all bonuses, and never free XP.** Free XP is its own field, `freeXP`,
  and isn't part of `xp`.
- `credits` = `factualCredits` + `eventCredits` in all 60, and the event part is about a third of the total. The
  replay's account summary matches `factualCredits` in 53 and neither figure in 7, so the credit total is **not settled**.
- Costs are separate and in credits: `autoRepairCost`, the first value of `autoLoadCost` and of `autoEquipCost`.
  They came to 963,066 over the 60 battles, against 2,613,137 earned before the event bonus.
- **Proven in the garage:** the UDES 14 Alt 5 went from 32,238 to 38,470 XP over one battle, a rise of 6,232. The
  replay's `xp` was 6,232.
- No XP-on-the-tank field was found in the API, so Jack types the starting point once. `tanks/stats` `all.xp` is lifetime
  XP without the event bonus (465 against 4,720 for the Type 95 Ha-Go), so it can't fill gaps.
- **Off-stream battles count.** From the moment a target is set, add up every finished replay for that tank, including
  ones saved while the app was closed. They move the bar but stay out of tonight's stats and Last battle. Compare the
  number of replays with the API's battle count for the tank, and say on the dashboard if some are missing.
- `encyclopedia/vehicles` gives `next_tanks`, `prices_xp` and `price_credit`. Example: Škoda T 25 to Škoda T 17 is
  50,750 XP and 1,441,300 credits. Some modules must be researched first, and their XP isn't in that price, so the
  XP needed starts at the list price and Jack can add them. Discounts aren't covered either.
- `account/info` accepts `private.credits`, the real balance, with Jack's sign-in. Use that for credit targets if it
  proves up to date, rather than adding up replays: it also counts purchases and sales. It works, but it lags: see below.

**Settle before credit targets**
- How quickly `private.credits` changes after a battle. On 24 December at 20:45 the account data was still from about 17:32
  (`updated_at`), and hadn't moved after a finished battle. Tank targets don't depend on this.

- **Accept when:** two overlapping battles in different tanks each move their own target, and the bar matches the XP
  shown in the game after three battles in a row.
- Tanks first. Last battle could follow for Warships, which already has the results.

### T4: Tanks chaos
A `wot` profile: keys, screen regions, effects and handicap cards. Chaos is currently fixed at start-up, so
switching also has to swap the effects, regions and covers safely.
- **Accept when:** switching clears every active effect first, the kill switch works throughout, and keys are
  only blocked while the selected game is focused.

### T5: Tanks challenges
Objectives for Bingo, The Gauntlet and Chat vs Me, once those modes exist.

## 5. Rules that still apply
Read-only: never write to, move or delete game files; no game memory, no input, no mod of our own. Works with
zero chatters. Low-key tone, British English, and no military theming beyond the game's own terms.

## 6. Questions for Jack
1. Is ASIA the only Tanks account to support? (Default: yes.)
2. Which battle types count? All 41 saved replays are type 1, taken to be random battles. (Default: random only.)
