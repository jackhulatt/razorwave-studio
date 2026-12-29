# Build pack: one stream app (Bingo, The Gauntlet, Chat vs Me, chat bingo)

This folder is the complete plan for the next big piece of work in `razorwave-studio`. It's written for a Claude Code instance working in this repo, and for Jack reviewing it.

**Goal:** merge the existing chaos engine and ship selector into **one stream app** with **one control dashboard** and **one set of OBS browser sources**, then build three challenge modes on top (Bingo, The Gauntlet, Chat vs Me), a **preview mode** for designing and testing without a game running, and later **chat bingo** (viewers play along on their own cards on a public page on the VPS).

## How to use this pack
1. Read the files in order. `00` and `01` are required before writing any code
2. Work milestone by milestone (`09-milestones.md`). Each milestone has acceptance criteria; don't start the next until Jack has tried the current one
3. Before each milestone, check `10-open-questions.md`: ask Jack anything still open that affects it, and record his answers there
4. At the end of every working session, update `STATUS.md` in this folder (what's done, what's left, decisions). Jack's planning chat reads it

## Files
| File | What it covers |
|---|---|
| `00-context.md` | Who Jack is, the channel, goals, setup, rules every feature must follow |
| `01-current-code.md` | What already exists in the repo (chaos, selector, streamui, wows, analytics) and how it works |
| `02-architecture.md` | The single app: process, port, modules, state, event log, migration plan |
| `03-web-interface.md` | Control dashboard, the three OBS sources, preview mode, visual design |
| `04-battle-loop-and-content.md` | The battle loop all modes share; objectives, handicap deck and rule files |
| `05-mode-bingo.md` | Bingo: class cards, Random Ship Bingo, scoring, board generation |
| `06-mode-gauntlet.md` | The Gauntlet |
| `07-mode-chat-vs-me.md` | Chat vs Me |
| `08-audience-and-chat-bingo.md` | Chat input, votes, sabotage meter, fallbacks; chat bingo on the VPS |
| `09-milestones.md` | Build order with acceptance criteria and test plan |
| `10-open-questions.md` | Decisions still needed from Jack, with proposed defaults |
| `11-replays.md` | Reading the WoWS replays folder: automatic battle start/end, results and stats (milestone M1b) |
| `12-stream-layout.md` | Stream overlay layout: facecam frame, chat, alerts, chaos HUD slots and scenes (plan) |
| `13-overlay-panels.md` | Overlay panels by mode, Jack's own text and choices, a new look (plan) |
| `14-world-of-tanks.md` | World of Tanks mode: the game switch (T1) and automatic battles (T2) and tank spin (T3) and grind cards (T3b), all built; then chaos and challenges (plan) |
| `15-read-aloud.md` | Reading alert messages out with a voice: safety, the voice, order of work |
| `16-overlay-look.md` | Nightfall: a new look for the port and battle overlays to match the alerts (built) |
| `seed/objectives.md` | Starting objective pools (from the paper bingo cards) |
| `reference/bingo-card.html` | The approved card design as a working HTML/CSS reference |
| `reference/*.png` | Rendered paper cards (the approved look) |
| `STATUS.md` | Progress log, kept up to date by whoever is building |

## Ground rules (short version; details in `00-context.md`)
- Every feature must work with **zero chatters**. Chat is a bonus layer with a random/automatic fallback
- Low-key, dry tone. **No naval/military theming or grand branding**
- Chaos effects **only restrict** Jack's own input/screen. Never inject input, read game memory or automate play
- Handicaps are **team-safe**: they make Jack worse, never force him to hurt his team
- **No gambling**: no viewer prizes decided by chance (shoutouts and leaderboards only)
- Don't break what works: the chaos engine and ship selector are used on stream already. Keep them runnable until the new app replaces them
- Tests + ruff before every commit; a branch per milestone; never commit secrets or `data/`
