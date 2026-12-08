# 07: Chat vs Me (build third)

A game show: Jack scores points by doing well; chat scores points by sabotaging him. First to the target wins. Name is plain on purpose (no "Captain vs Mutineers").

## Rules (defaults, all configurable)
- **Jack scores**: survive a battle +2, complete the battle's bonus objective +2, beat his average damage +2, a Kraken +5, win +1 (kept small so team luck doesn't decide the game)
- **Chat scores**: Jack dies in the first 5 minutes +2, fails the bonus objective +2, each card Jack fails to obey/complete +1, loss +1
- First to **20** wins; or best score after N battles
- Each battle has one **bonus objective** (drawn from the objective pool for Jack's current class)

## Sabotage meter (the audience economy)
- One **shared meter** for chat. It fills over time (so it works with zero chatters) and faster with chat activity/commands (so one active viewer is as effective as a crowd)
- Spending options (costs configurable): **pick the next card**, **upgrade** the active card to a harder version, **add** an extra card, **swap** a card, **emergency sabotage** (immediate, expensive)
- With nobody spending: when the meter is full, the system plays a random card automatically and the game carries on
- Limits: max active cards, cooldowns, no cards mid-way through the result form

## Cards
- From the handicap deck (`04`): PC-enforced (chaos effects) or honour rules shown on screen; **team-safe only**
- Difficulty tiers matter: upgrades move a card up a tier

## Display
- `/overlay` widget: JACK vs CHAT score, the meter, active card(s) with timers
- `/intermission`: scoreboard, last battle's result, the card chat is lining up next
- End screen: winner, best sabotage of the game (from the log)

## Platforms
- Chat commands work on both YouTube and Twitch through Streamer.bot (baseline). Twitch channel points/native polls and YouTube polls are optional extras later (check whether YouTube polls can be created programmatically before promising them)

## Acceptance
- A full game can be played with zero chatters (meter auto-plays random cards) and with chat commands; scores, meter, cards and timers are correct; overlays update live; persists across restarts
