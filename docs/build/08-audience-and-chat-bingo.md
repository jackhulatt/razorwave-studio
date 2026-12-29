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
- **`!prime` and `!lurk`** (28 December) are ordinary replies, so Jack can reword them on the Commands tab.
- **One chat only:** a reply can be for both chats, YouTube or Twitch. In the other chat it stays quiet and isn't in
  `!commands`. A Twitch-only one can be 500 characters, Twitch's limit. `!prime` is Twitch only (Jack: "it's only a twitch thing").
- **`!build`** (28 December) gives what's on the ship or tank being played, next or last, the same one as `!ship`. Until the app
  has read a build since it started, it stays quiet and isn't in `!commands`.
  - Tanks: equipment and crew skills, the ones most of the crew share first, from the [game mod](14-world-of-tanks.md) (1.1.0).
  - Warships: upgrades and captain skills, the most expensive first, from the
    [battle's own file](11-replays.md#upgrades-and-captain-skills-built-28-december-2026). No mod.
  - One message on Twitch. On YouTube, two if it's over 200 characters: what's fitted, then the skills, as many as fit.
- **Chat reminders** (the donate link, and on Twitch the Prime sub second): posted unasked every 60 minutes (15 to 240, or off) on YouTube and Twitch, each with its own
  switch and its own wait. The `!donate` reply goes first, then up to five other wordings take turns. Only while someone
  has written in that chat in the last 30 minutes. The first waits the full time, and a viewer's own `!donate`, or a
  Ko-fi tip, starts the wait again. No `!donate` reply, no reminders.
- `!vote` answers the vote that's open, Jack's own or a chaos one. A reply can't start with `!` or `/`, so it can't set off another command.

### Supporters: Ko-fi tips and Twitch subs (built 27 December 2026)
`live/supporters.py`, saved in `data/live/supporters.json`, run from the Commands tab.

- **Flow:** Ko-fi → webhook on Streamer.bot's website → Streamer.bot → `StreamerBotClient` (`support`) →
  `LiveApp._supported`. Twitch subs, resubs and gifts come from Streamer.bot directly.
- **In chat:** one line of thanks. A Ko-fi one goes to both chats, a Twitch one to Twitch. Several gifts at once are one line.
- **On stream:** a "Thank you" page in the side panel between battles, newest first, for 30 days. Nothing without supporters.
- **Never kept:** amounts and messages. The only message shown is a public tip's, on its [alert](#alerts-on-stream-built-27-december-2026).
  Nobody is ranked, and a tip buys nothing (see the rules below).
- **Private Ko-fi payments** are thanked as "Someone" and never listed. Only a plain "public" from Ko-fi counts.
- **Names** on Ko-fi are free text, so links and anything starting with `!` or `/` become "Someone". There is no swear
  filter: Jack removes a name on the Commands tab. He can add earlier supporters there too, which posts nothing.
- Streamer.bot's docs don't show the Ko-fi event's fields. The names come from Streamer.bot 1.0.7 itself, and both
  its spelling and Ko-fi's are read. Ko-fi's own test tip worked on 27 December.

### Alerts on stream (built 27 December 2026)
`live/alerts.py`, switches saved in `data/live/alerts.json`, run from the Alerts tab, drawn by `/el/alerts`.

- **Flow:** Streamer.bot → `StreamerBotClient` (`support`) → `Alerts.arrives` → one `current` card in the live state. The app
  decides what shows and for how long, so every page agrees.
- **Kinds:** Twitch follows, subs, resubs, gifts, bits and raids; YouTube members, milestones, gifted memberships, Super Chats
  and Super Stickers; the biggest winner of a prediction, from 500 points up.
- **Twitch predictions (29 December):** the app's or one Jack runs himself. Twitch names the top predictors, but Streamer.bot's
  docs don't say whether it passes them on. With names, the biggest winner gets the card. Without, it says "12 people · Called
  it on Twitch." The log's `twitch_prediction_winner` lines say which it was (`had`: `name`, `count` or `nothing`).
- **Ko-fi (29 December, in place of Ko-fi's own alert box):** tips, monthly support, shop orders and commissions, from the
  same Streamer.bot events as the thank-yous. A payment that isn't public shows no name and no message.
- **Look (Jack, 29 December):** `live/web/alertcard.js`. The card is cut along the horizon of his Starting soon artwork. The sun
  rises out of the cut past the top edge, then sinks as the time runs out. A sky for each event: blue dusk for follows, his
  purple sunset for subs and members, golden for gifts, moonlight for bits and Super Chats, blazing red for raids, green
  northern lights for Ko-fi (Jack doesn't drink coffee, so tips say "Repair bill sorted"), daybreak for predictions. He turned down a number inside the sun.
- **Wording:** sincere and short, with the name on its own line: "New follower · Ann · Thank you. No returns." Nothing on a
  paid alert should read as a refund policy.
- **Queue:** each follower gets a card of 5 seconds, others 8 to 12, after an empty half second. Everyone else is thanked one by one, however many are waiting.
  Follows wait behind them, and stop altogether once 5 others are waiting or 20 follows are (follow bots): new ones get no
  card until the queue has emptied (Jack, 29 December). Following again gets no second card until the app restarts.
- **Queue on the Alerts tab (29 December):** who's showing and who's waiting, in order, with their messages, so Jack can read
  one before it goes out. He can show one next, hide its message or remove it (`alert_queue`). Recent lists the last 30: shown,
  skipped, removed, or missed in a rush. Any of them can be shown again. Names stay in memory, so a restart empties both.
- **Pause:** the card showing finishes, then nothing shows until Jack carries on, except a test or one he lets through. The
  count by the Alerts tab's name says "Paused" from every tab. It's never saved: a restart always shows alerts.
- **Messages:** a Twitch resub's or cheer's, a Super Chat's or YouTube member milestone's, and a public Ko-fi tip's or first monthly
  payment's, up to 160 characters, never with a link. They can be [read out](15-read-aloud.md) (29 December). A
  shop order's or a commission's never shows, as it can hold somebody's details. Jack's word list holds a message
  until he allows it, and hides names and side-panel chat with a listed word. Ask me first holds every message, and is off.
- **Amounts:** a Ko-fi tip or monthly payment always shows how much, also when the name is private, and so do Super Chats and Super Stickers
  (Jack, 29 December). An amount that can't be read is left out. Shop orders and commissions don't show one, and none is read out or saved. Names and messages are never saved by the alerts.
- **Sound (28 December):** an open dashboard asks for it (`alert_take`) and plays it, so Jack hears it and viewers get it through
  Desktop Audio. One page gets it, within 0.5 s; if none asks, `/el/alerts` plays it after 0.75 s, for viewers only. So a
  closed, sleeping or never-clicked dashboard (browsers block sound until a click) costs viewers nothing. "Play it on this
  page" on the Alerts tab turns it off, which is needed if Desktop Audio is ever muted in OBS.
- **What it sounds like (Jack, 29 December):** `live/web/alertsound.js`, made in code with no samples. A blade as the card is cut
  (he picked it over a swish), then a short synthwave phrase for each sky, kept at the loudness of the old ones. The card comes
  in half a second after the alert starts, so by the cut it's settled which page plays the sound, and the two land together.
- **Older Streamer.bot:** if it refuses these events, the app asks again without them, so chat and thank-yous still work.

### Votes from the dashboard (built 27 December 2026)
`live/votes.py`, run from the Votes panel on the Live tab. Not Twitch's or YouTube's own polls: those can't share a count.

- **Flow:** `vote_open` posts one line in both chats → answers come back through `LiveApp.chat_in` → `Votes.cast` on the main
  loop → the combined count in the live state → `vote_close`, or the time running out, posts the result in both.
- **Answers:** `1`, `#1`, `!1`, `!vote 1` or the option's own words, and nothing else in the message. One per person, and a new one
  replaces it. Someone who answers in both chats counts twice: nothing links the two accounts.
- **Length:** the whole question has to fit YouTube's 200 characters. The form shows the line, or what's wrong with it.
- **Time:** 30 seconds to 10 minutes, or until Jack closes it (an hour at most).
- **Nobody votes:** nothing is posted, and nothing waits for it. A tie is called a tie. Jack decides either way.
- **On stream:** no card yet. Answers are left out of the chat box while a vote is open.
- **Chaos votes** use the same numbers, so the two are never open together: a chaos roll goes random while Jack's is open, and
  Jack's can't open during a chaos vote.
- **Kept:** the question and totals in the local event log. Who voted for what is only in memory until the vote closes. A
  tracked broadcast counts each voter, with no name, in the same Votes column as chaos votes.

### Predictions: win or loss, and damage (built 26 December 2026)
`live/predictions.py`, saved in `data/live/predictions.json`, run from the dashboard's Predictions tab.

- **Flow:** `LiveApp._watch_predictions` opens one as a battle starts and settles it from that battle's saved outcome.
  The outcome comes by itself in both games, also for battles left early (`11-replays.md`, "Results that come late").
- **Several at once:** one takes bets (`current`); battles left early wait for their result (`waiting`). Their result names the
  battle: "Battle 3 was a win."
- **On stream (28 December):** a card at the top of `/el/battle-chat` while bets are open: the question, what to type on
  each platform, the countdown and the YouTube bets. If anyone bet, it stays 8 seconds after closing.
- **Twitch:** `DoAction` runs `RW prediction open`, `settle` (with `%winner%`, 0 for a win, 1 for a loss) and `cancel` (with `%id%`).
  The app only settles one it saw Twitch confirm, so a prediction Jack opens himself is never touched. Twitch takes one at
  a time: the next waits until Twitch says the last is over, or sits out if that takes over a minute.
- **Cancelling on Twitch** is a C# action. Streamer.bot's Cancel Active Prediction only finds one that isn't locked yet
  (its docs, checked 28 December), which left one open and blocked 16 on 27 December.
- **Damage number** (`live/averages.py`): (his damage + 10 × typical) ÷ (his battles + 10), rounded. Typical is the public
  figure for the vehicle (wows-numbers, XVM's WN8 list; Wargaming's API has only one player's own) times how he usually
  compares. A vehicle missing from the list uses its tier and class. Fetched weekly into `data/live/damage.json`.
- **Damage rounds:** exactly the number counts as over. No replay reading, or no fair number, asks win or loss instead. A
  different vehicle than expected, or a replay without a damage figure, gives the points back. On Twitch the title changes
  each time, so `RW prediction damage` is a small C# action: the docs don't say Create Prediction can take a variable.
- **YouTube:** `win` or `loss` alone bets 100 (or what's left), `win 250` or `win all` another amount, and `!bet win 250` still
  works. It only counts when it's the whole message. 3 minutes to bet; for a minute after that the bot answers that it's
  too late. 500 points to start, 10 a minute for chatting, 300 a day at most. One bet per person per battle, and a new one
  replaces it. A right answer pays double, so it works with a single viewer. A bet counts even if the bot stays quiet.
- **Quiet chat:** the opening line is only posted if someone wrote in YouTube chat in the last 30 minutes, and the
  result only if somebody bet.

Agreed rules:
- Channel Points on Twitch, our own points on YouTube, never exchanged for each other.
- No prizes: points buy leaderboard places and shoutouts only, and donations never earn them.
- Only about the games being played (win, damage, kills, a grind), never slots or roulette.
- Settled from the replay or Wargaming's stats; no result means everyone is refunded.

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
