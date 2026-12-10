# 00: Context

## Jack and the channel
- Jack runs **Razorwave** (YouTube @RazorwaveTV, ~1.9k subscribers), mostly World of Warships (WoWS). He streams on **YouTube (main) and Twitch** and makes edited YouTube videos
- His signature video format is the **Idiot's Guide** (fast, comedic ship reviews). The stream side is moving towards **DougDoug-style challenge content**: arbitrary rules, randomness, audience participation, escalating stakes, built so it can later move to other games
- Goals: get monetised (needs ~4,000 long-form watch hours in 12 months; he's at ~800), build a coding/data portfolio (this repo is public), grow beyond WoWS
- Time is limited (~10–15 h/week for recording, editing and streaming). **Editing is the bottleneck**, so features should make edits faster
- British English for anything Jack's audience sees

## Jack's setup
- Windows PC. Main monitor **2560×1440** runs WoWS in **borderless windowed** mode. Second monitor: OBS, Firefox (control pages), Streamer.bot
- **OBS** for streaming and recording. **DaVinci Resolve** for editing
- **Streamer.bot** merges Twitch + YouTube chat. Its WebSocket server is on `localhost:8080`, auth on (`STREAMERBOT_PASSWORD` in `.env`), bot accounts logged in for posting
- WoWS: **EU server**, in-game name **Razorwave** (account_id 504728957)
- A Debian/Ubuntu **VPS with Docker** (also hosts an unrelated EVE Online app: don't touch its containers)
- Python 3.11+, uv, DuckDB, pytest, ruff. Repo: `C:\Users\jhula\Documents\code\razorwave-studio` → github.com/jackhulatt/razorwave-studio

## Rules every feature must follow
1. **Works with a tiny audience.** Zero viewers must be fine; one viewer should matter as much as a crowd. Every chat-driven action needs a random or automatic fallback
2. **Tone: low-key, dry, cringe-free.** No naval/military theming, no "Admiralty"/"Captain"/"Mutiny" style names. Plain names and dry jokes (existing examples: chaos covers say "vibes only."; cards say "aim for the middle.", "5 kills. sure.", "full house +25 (lol)")
2b. **The overlay supports the stream; it isn't the show** (Jack, 9 Dec 2026). Clean and supplementary: it gives viewers the facts they need (which battle, the score, the ship, what's restricting Jack) and nothing more. No commentary, no filler lines, no placeholder text ("not picked yet", "no battles yet"): when there's nothing to show, show nothing. Keep it out of the way of the game and Jack. Where this clashes with the dry jokes in rule 2 (selector card lines, chaos covers), see Q30
3. **Chaos effects only restrict**: block Jack's keys/mouse or cover parts of his screen. Never inject input, read or modify game memory/files, or automate play. (Separate from chaos: the app may *read* the replays folder the game writes, never change it; Jack, 9 Dec 2026, see `11-replays.md`) (Wargaming bans software that interferes with the game or gives an advantage). Always a kill switch, auto-expiry, and keys only blocked while WoWS is focused
4. **Team-safe handicaps.** Handicaps make Jack worse; they must not force him to hurt his team (no "abandon your flank", no "must push", no "suicide"), and names mustn't sound like team damage
5. **No gambling.** Viewers can trigger random challenges for Jack, but nothing of value is ever given to viewers by chance. Winners get shoutouts and leaderboard places only
6. **Made for the edit.** Log timestamped events (battle start/end, squares ticked, stages passed/failed, effects, spins, viewer wins) in the shared JSONL event-log format so the edit can jump to moments
7. **Don't overbuild.** Jack's own spec says the software supports the content, not the other way round. Ship something playable early and refine from real streams
8. **Don't break live tools.** The chaos engine (`start_chaos.bat`) and ship selector (`start_selector.bat`) are used on stream. Keep them working until the new app fully replaces them

## Names
- App: working name **stream kit** (package name to confirm, see `10-open-questions.md`; default `live`)
- Modes: **Bingo**, **The Gauntlet**, **Chat vs Me**
- Mechanics: **sabotage** (chat imposes a handicap), **sabotage meter** (chat's shared resource), **handicap deck**, **bonus square ×2**, **chat adds a square**
- Viewer feature: **chat bingo**
