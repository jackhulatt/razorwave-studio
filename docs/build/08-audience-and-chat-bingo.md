# 08: Audience layer and chat bingo

## Audience layer (shared by all modes)
- **Input:** Streamer.bot WebSocket (localhost:8080), Twitch + YouTube chat, reusing `chaos/chat.py`. Commands are the cross-platform baseline (e.g. `!vote 2`, `!sabotage`, `!add <objective>`, `!bingo`); keep a small, discoverable set and document them for Jack's chat panel
- **Votes:** reuse `chaos/vote.py` (one vote per person, minimum voters, else random)
- **Every audience action has a fallback** (random choice, auto-play, timer) so nothing waits on chat
- **Moderation:** suggestions (e.g. a nominated objective) queue on the dashboard for Jack/mods to approve; display names are filtered before they appear on stream; mods can hide a name
- **Posting:** announcements via the Streamer.bot bot account (existing), never in preview/dry-run
- **Later:** Twitch channel points and native polls; YouTube polls only if they can be automated

## Chat commands (built 26 December 2026)
`live/commands.py`, saved in `data/live/commands.json`, edited on the dashboard's Commands tab.

- **Flow:** Streamer.bot message → `LiveApp.chat_in` → main loop → `Commands.ask` → posted on that platform only.
- **Game commands** answer from the current session, so `!tonight` counts the same battles as the Tonight panel.
- **Replies** are Jack's own text, 200 characters at most (YouTube's limit), for both games or just one.
- **Limits:** one answer per command per platform every 20 seconds (adjustable), five answers per platform in 20 seconds.
- **`!tip` and `!kofi`** give the `!donate` reply and share its wait, unless Jack writes a reply under that name.
- **Donate reminders:** posted unasked every 60 minutes (15 to 240, or off) on YouTube and Twitch, each with its own
  switch and its own wait. The `!donate` reply goes first, then up to five other wordings take turns. Only while someone
  has written in that chat in the last 30 minutes. The first waits the full time, and a viewer's own `!donate`, or a
  Ko-fi tip, starts the wait again. No `!donate` reply, no reminders.
- `!vote` stays with the chaos votes. A reply can't start with `!` or `/`, so it can't set off another command.

### Supporters: Ko-fi tips and Twitch subs (built 27 December 2026)
`live/supporters.py`, saved in `data/live/supporters.json`, run from the Commands tab.

- **Flow:** Ko-fi → webhook on Streamer.bot's website → Streamer.bot → `StreamerBotClient` (`support`) →
  `LiveApp._supported`. Twitch subs, resubs and gifts come from Streamer.bot directly.
- **In chat:** one line of thanks. A Ko-fi one goes to both chats, a Twitch one to Twitch. Several gifts at once are one line.
- **On stream:** a "Thank you" page in the side panel between battles, newest first, for 30 days. Nothing without supporters.
- **Never kept or shown:** amounts and messages. Nobody is ranked, and a tip buys nothing (see the rules below).
- **Private Ko-fi payments** are thanked as "Someone" and never listed. Only a plain "public" from Ko-fi counts.
- **Names** on Ko-fi are free text, so links and anything starting with `!` or `/` become "Someone". There is no swear
  filter: Jack removes a name on the Commands tab. He can add earlier supporters there too, which posts nothing.
- Streamer.bot's docs don't show the Ko-fi event's fields. The names come from Streamer.bot 1.0.7 itself, and both
  its spelling and Ko-fi's are read. Ko-fi's own test tip worked on 27 December.

### Predictions: win or loss, and damage (built 26 December 2026)
`live/predictions.py`, saved in `data/live/predictions.json`, run from the dashboard's Predictions tab.

- **Flow:** `LiveApp._watch_predictions` opens one as a battle starts and settles it from that battle's saved outcome.
  In Warships that is when Jack saves the form (a replay only suggests); in Tanks the replay saves it.
- **Twitch:** `DoAction` runs `RW prediction open`, `settle` (with `%winner%`, 0 for a win, 1 for a loss) and `cancel`.
  The app only settles one it saw Twitch confirm, so a prediction Jack opens himself is never touched.
- **Damage number** (`live/averages.py`): (his damage + 10 × typical) ÷ (his battles + 10), rounded. Typical is the public
  figure for the vehicle (wows-numbers, XVM's WN8 list; Wargaming's API has only one player's own) times how he usually
  compares. A vehicle missing from the list uses its tier and class. Fetched weekly into `data/live/damage.json`.
- **Damage rounds:** exactly the number counts as over. No replay reading, or no fair number, asks win or loss instead. A
  different vehicle than expected, or a replay without a damage figure, gives the points back. On Twitch the title changes
  each time, so `RW prediction damage` is a small C# action: the docs don't say Create Prediction can take a variable.
- **YouTube:** 500 points to start, 10 a minute for chatting, 300 a day at most. One bet per person per battle, and a new one
  replaces it. A right answer pays double, so it works with a single viewer. A bet counts even if the bot stays quiet.
- **Quiet chat:** the opening line is only posted if someone wrote in YouTube chat in the last 30 minutes, and the
  result only if somebody bet.

Agreed rules:
- Channel Points on Twitch, our own points on YouTube, never exchanged for each other.
- No prizes: points buy leaderboard places and shoutouts only, and donations never earn them.
- Only about the games being played (win, damage, kills, a grind), never slots or roulette.
- Settled from the replay; no result means everyone is refunded.

## Chat bingo (viewers play along; hosted on the VPS)
Build after Bingo works and the VPS deployment (analytics branch `brief-06-analytics-upkeep`, `docs/DEPLOY.md`) is live.

### How it plays (proposed; confirm open questions with Jack)
- A viewer types `!bingo` in Twitch or YouTube chat → the bot replies with a **personal link** (or they visit the site and enter their chat name). No accounts or logins
- Their card has the **same objectives as Jack's current board**, shuffled into a different layout per viewer
- **Marking is automatic** (recommended): when Jack/a mod ticks an objective, every viewer card with that square marks itself live
- First viewer(s) to complete a line are announced on stream (overlay toast + chat message); "@name needs 1 square" moments; per-stream and all-time leaderboards
- **Shoutouts and leaderboards only**, no prizes (no-gambling rule)
- Optional "streamer squares" that Jack/mods tick (e.g. "gets detonated", "blames the team", "says 'unlucky'")
- One viewer can play; with zero, nothing changes for Jack's game

### Architecture
- **Jack's PC stays the source of truth.** The local app **pushes** game events (game start + objective list, each tick, game end) **outbound** to the VPS over HTTPS with a shared secret. Nothing on the VPS can reach into the PC
- **VPS service** (`chatbingo/` in the repo, new container in the existing compose setup): small Python web app, its **own SQLite DB** (no access to the analytics DuckDB or any other volume), SSE to viewer pages
- **Public only via a reverse proxy with automatic HTTPS** (e.g. Caddy) on a subdomain Jack chooses; the analytics dashboard stays private behind the SSH tunnel
- **Chat bridge**: Streamer.bot on the PC sees `!bingo`, the local app gets/creates the viewer's card on the VPS and posts the link back to chat
- Viewer identity: platform + display name; each card link carries a random token so others can't claim it
- Overlay widget on stream: players, closest to bingo, winners (the local app pulls a summary from the VPS)

### Design
- Same printed-card look as Jack's board (`03`, `reference/`), **mobile-first** (most viewers are on phones while watching): the 5×5 grid must be readable at phone width; header with the viewer's name, the game ("Random Ship Bingo · battle 4/10") and their status ("2 away from a line")

### Safety and privacy
- Store only platform, display name, card token and game history; delete game data after a set number of days (agree with Jack)
- Rate-limit card creation; filter names; minimal container (no SSH keys, no other volumes, restart policy, capped logs)

### Acceptance
- A fake game pushed from the local app shows on a phone card in real time; `!bingo` returns a working link on both platforms; ticks mark viewer cards within a couple of seconds; winners are detected and announced; works with one viewer; the public service can't read anything else on the VPS
