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
- The locked tank is on the battle from the start. The game's own files still win: a different tank replaces it,
  with a note on the dashboard.
- **Accept when:** the spin only offers tanks in Jack's garage and the locked tank carries into the battle.
- Check picture quality on the large card, and label tier XI properly (the ship code shows 11 as a star).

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
