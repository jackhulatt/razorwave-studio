# 04: The battle loop and shared content

## The battle loop (every mode runs on it)
1. **Between battles** (intermission shown): mode-specific prep, e.g. spin a random ship (selector), draw/apply a sabotage card, show the board
2. **Start battle** (dashboard button or hotkey): the overlay switches to the in-battle layer; handicaps that last "this battle" activate; event logged
3. **In battle**: Jack or a mod can tick objectives live (hotkey or dashboard); chaos effects run as configured
4. **End battle** (button/hotkey): a quick **result form**: win / loss / draw, survived yes/no, and the mode's objectives (tick what happened). Pre-fill what's known. Must take seconds
5. **Scoring and progression**: the mode updates (squares, lines, stage pass/fail, points); toasts on the overlay; intermission updates
6. Repeat until the mode's end condition; then an **end screen** (summary, final score, best moments list from the event log)

Later (not in the first milestones): after each battle, compare Wargaming achievement counts and per-ship stats with the previous snapshot (`wows`) and **suggest** ticks (Kraken, First Blood, Confederate…) once their update delay is known. Never auto-tick without Jack's confirmation.

## Content files (editable, in the repo, validated on load)
### Objectives (`content/objectives.toml`)
Fields:
- `id`, `name` (short, sentence case), `note` (optional, very short, dry)
- `difficulty` per class: e.g. `{ dd = 2, ca = 2, bb = 3 }`; a class missing = not in that class's pool
- `class_lock` (optional, for random-ship cards: only counts in that class)
- `damage` thresholds scale by class where relevant (e.g. "Deal Xk damage" with class-specific X)
- `verification`: `manual` | `achievement:<name>` | `ribbon:<name>` | `stat:<field>>=<n>` (informational now, used for suggestions later)
- `category` (combat, objective play, survival, achievement, silly)
- `modes` (which modes may use it)
Points by difficulty: easy 1, medium 2, hard 3, very hard 5, "good luck" 8.
Before an achievement goes into the production pool, check its current in-game requirement (achievements change between patches). Start from `seed/objectives.md`, aim for 50–75 objectives.

### Handicap deck (`content/handicaps.toml`)
- `id`, `name`, `description` (one line, dry), `difficulty`, `duration` (seconds / this battle / until next death)
- `enforcement`: `chaos:<effect_id>` (PC-enforced via the chaos engine), `honour` (shown on screen, Jack follows it), or `hybrid`
- `team_safe = true` is required for every card (reject on load otherwise)
- Classes it applies to; exclusions (can't combine with…)
- Starting deck: the 19 chaos effects + honour cards such as "No HE" (AMMO LOCK hybrid), "No repair party", "Torpedo the next battleship you see", "Stay within 5 km of a teammate" (rename from "Friendly Fire"), "Change ammo after every salvo", "Prioritise this ship". Drop anything that makes Jack abandon his team

### Mode rules (`content/modes/*.toml`)
Points, line bonuses, battle counts, Gauntlet stages and safety valves, Chat vs Me scoring and meter economics. All configurable; defaults in the mode files.

## Event log
Shared JSONL (`ts`, `t`, `tool`, `mode`, `type`, payload). Types at least: session_start/end, battle_start/end (+result), square_ticked, line_completed, stage_passed/failed, card_played, effect_start/end (chaos), ship_spin_result/ship_locked (selector), vote_open/close, chat_bingo_winner. If OBS WebSocket v5 is available, also store the recording timecode (brief 02 left this as a TODO).
