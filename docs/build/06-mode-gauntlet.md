# 06: The Gauntlet (build second)

"Five stages. Fail one and you start again." Jack's favourite for video narrative: an hour climbing to stage 4, then a reset.

## Rules (defaults, all configurable)
- 5 stages of rising difficulty; one battle per attempt at a stage
- Pass → next stage. Fail → back to stage 1 (unless a safety valve applies)
- The run ends when stage 5 is cleared, or when the session ends
- **Persistent across streams**: each stream is "attempt #n"; the all-time **best stage reached** and best run are saved and shown ("best: stage 4")

## Stages
- Mostly **individual** objectives (damage, kills, achievements), not team wins: wins depend on 11 other people and make resets feel random. A win can be a bonus or a later-stage requirement at most
- **Calibrated to Jack's own numbers** (`wows` per-ship/class averages): e.g. stage 2 = "deal more than your average damage in this ship", stage 3 = "1.5× your average"
- Example ladder (tune with Jack): 1 sink a ship · 2 beat your average damage · 3 Devastating Strike or 2 kills · 4 survive with 1.5× average damage · 5 Kraken or High Caliber (the final stage should be hard but not near-impossible; offer "pick one of two" at stage 5)
- Optional: random ship per stage via the selector

## Safety valves (configurable; choose with Jack)
- Two tries per stage, or a checkpoint at stage 3, or an earnable shield (e.g. completing a bonus objective earns one save), or none for "hardcore"

## Handicaps
- From stage 2 onwards, a handicap can be added per stage (chat sabotage or random), scaling with the stage (stage 2: easy card, stage 5: hard card), capped at one or two active

## Display
- `/overlay` widget: the 5-stage bar (current stage highlighted, cleared stages filled), current objective, active handicap, attempt number
- `/intermission`: the ladder with all stage objectives, attempt #n, best ever, run history this stream ("Run 3: died at stage 2")
- Reset moment: a deliberate, funny beat (the bar drains back to 1; a dry caption). Log it, since it's an edit highlight

## Acceptance
- Configure stages and valve, start a run, pass/fail stages from the result form, resets work, best stage persists across restarts and streams, overlay/intermission update live, works with no audience
