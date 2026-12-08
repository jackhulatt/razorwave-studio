# 09: Milestones

Work on a branch per milestone (`live-m1-shell`, …), tests + ruff green before each commit, merge to `main` only after Jack has tried it. Update `STATUS.md` at the end of every session.

## M0: Agree the open questions
Read everything, read the code, then go through `10-open-questions.md` with Jack (at least the M1/M2 ones). Record answers there.

## M1: The shell (one app, one dashboard, three sources, preview)
- New package + `start_live.bat` (admin), serves on 8765
- Chaos engine and ship selector running inside it as modules; their controls available in the new dashboard; old URLs still work or redirect; old launchers still work as fallback
- Session + battle loop with start/end battle and the result form (no modes yet beyond a "free play" placeholder)
- `/overlay`, `/intermission`, `/masks` serving; `/preview` with scenario switcher and simulate
- Shared event log; state persistence and restore
- Content loading + validation for objectives/handicaps/mode files (seeded from `seed/objectives.md`)
- **Accept when:** Jack can run one launcher, drive chaos and the selector from the new dashboard, use the same OBS sources, start/end battles, see the preview, and restart without losing state

## M2: Bingo
- Everything in `05-mode-bingo.md`: generation, class cards, Random Ship Bingo with selector spins and class locks, scoring, lines, persistence, overlay widget, intermission board in the approved style, end screen
- Audience extras (chat adds a square, bonus ×2, sabotage per battle) with fallbacks
- **Accept when:** Jack plays a full 10-battle Random Ship Bingo game on stream with no chat interaction, and another with chat commands

## M3: The Gauntlet
- Everything in `06-mode-gauntlet.md`
- **Accept when:** a run with at least one reset is played on stream; best stage persists to the next stream

## M4: Chat vs Me
- Everything in `07-mode-chat-vs-me.md`
- **Accept when:** a full game is played with zero chatters (auto-played cards) and one with a chatter spending the meter

## M5: Chat bingo
- Everything in the chat bingo part of `08` (needs the VPS deployment live and a domain decision)
- **Accept when:** viewers on phones play along during a real stream

## Later (not in this pack's scope unless Jack asks)
- Auto-suggesting squares from Wargaming achievement/stat snapshots
- OBS recording timecode in the event log; DaVinci Resolve marker export (separate brief)
- AI backseat captain (separate brief)
- Remove the old chaos/selector servers once Jack is happy

## Testing checklist per milestone
- Unit + server tests, ruff clean
- Headless renders of every page at 2560×1440 and 1920×1080, eyeballed for overlap/overflow (text must never clip or overflow a square)
- A dry-run session in `/preview` (simulate) covering the new mode end to end
- Jack's Windows test before merge
