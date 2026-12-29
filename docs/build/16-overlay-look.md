# The overlay's new look: Nightfall

**Status (29 December 2026): all 8 steps built on `codex/overlay-nightfall`, Warships badges included. It's the default look. Jack has streamed with steps 1 to 6 and loves it; the skies, tint and glide are new since then.** Jack picked the direction and has been through three rounds of notes. The
drawings are on a private board that only Jack can open: [Razorwave overlay concepts](https://claude.ai/artifact/EWpksdkowxZ8cUEMSCLszg#page-pick), page "The design".
"Nightfall" is a working name.

**Goal:** the port and battle overlays look like they belong with the [new alerts](08-audience-and-chat-bingo.md#alerts-on-stream-built-27-december-2026),
without competing with them or the game. The alert is the sunset; the overlay is the night around it.

## Rules
1. **The sun belongs to alerts.** Never one on the overlay.
2. **Bright pink (`#ff3fb4`) means an alert just happened.** The battle widget's slash is a dull plum, `#a34789`.
3. **Amber (`#ffb347`) marks a best** ("best this month", Ace Tanker, Expert) as well as its three jobs: things viewers can type (`win`, `loss`, a vote's numbers), the moment a spin or chaos roll lands, and
   every bar that counts something (Jack, 29 December). Blue is kept for wins.
4. **One slash, on the battle widget only**, and shallow. The port has none: ships sit on a sea and tanks on the ground.
5. **Nothing loops.** Today's movement stays: the spin, chat fading, cards taking turns. The one addition is [the glide](#extras-once-the-look-works-in-obs) when a new ship or tank comes up.
6. **Square corners.** No grid, no landscape, no shadows.
7. **The layout stays.** Every OBS source keeps its size and place (`live/layout.py` doesn't change), so Jack changes nothing in OBS.
8. The chat panel and the game's frame stay plain: new colours only.

In port the eye should go to the game, then the ship card, then chat.

## Colours

| Use | Colour |
|---|---|
| Behind everything in port | `#0a0719` |
| Panels in port | `#140d33` |
| Panels over the game | `rgba(17,10,44,.92)` |
| Under the widget's slash | `#241858` |
| Text | `#f7f3ff` |
| Labels, mode, map, "Playing next", "Current grinds" | `#b9b0de` |
| Things viewers can type, a landing, bars that count something | `#ffb347` |
| Win / loss | `#8cc4ff` / `#ff8088` (draw keeps `#e5c58a`) |
| The widget's slash | `#a34789` |
| Game frame | `#2a1f5c` |
| XP from before this battle, inactive dots | `#6d6399` |
| Card sky, top to bottom | `#0a0724`, `#140e40` at half way, `#281a5c` |
| Card hills, back to front | `#2a2063`, `#1f1750`, `#150f3c` |
| Sea, from the horizon down | `#352c86`, `#1f1856`, then the panel colour. Ripples `#8a80e0`, waterline `#b3abf2` |
| Ground, from the horizon down | `#43306b`, `#251a4c`, then the panel colour. Folds `#4d3878` and `#33245c`, stones `#5b4489` |

Labels on the panels measure 9.1:1 against 8.3:1 today. The Twitch logo measures 4.0:1 against 3.6:1.

## Port and garage
Sizes are pixels in the ship card's 568×469 source. Text sizes stay as they are in Combined unless given here.

- **Ship card.** The white card goes dark: dusk sky, low hills, and a sea with a flat horizon 300 px down. The sea fades into the panel
  by 384 px, leaving about 10 px of plain colour above the stats (Jack, 29 December: they looked cut off). The ship is up to 416×204, its keel at 370 px, floating: the sea covers its red underwater hull, with a thin bright
  waterline and a faint reflection. A few still ripples, none near the stats. Stars only at the sides, under the second line of text, never beside a name.
- **Text lines up by its ink, not its box.** Every line on a card starts at exactly 26 px and ends at 542. Letters carry their own space, so left alone "Last battle" starts
  3 px further in than "Victorious" (Jack spotted it, 29 December). Shift each line by its first letter's side space, and the right-hand words by their last letter's space plus
  the letter spacing. In the page, canvas `measureText` gives both (`actualBoundingBoxLeft` and `actualBoundingBoxRight`), once the font has loaded. Give the XP a line height of 0, or it pushes its line down 1 px.
- **Last battle (Tanks), with a grind.** The same sky over dark ground: horizon at 252 px, faded out by 322. The tank is up to 300×150 on the right,
  tracks at 306 px, with a soft shadow. Then "+2,140 XP", "to Emil I · 44%" and the bar, then the stats.
- **Last battle, no grind.** Laid out like the ship card: horizon at 300 px, faded out by 384. The tank is up to 380×190, centred at 326 px,
  tracks at 364 px. With a badge it's up to 336×190, centred at 368 px, so the longest guns (Manticore, Maus) stay clear. "+980 XP" goes at the right of the second line, in line with the class.
  The garage's own tank card uses the same scene.
- **Last battle (Warships).** New: see [below](#last-battle-for-warships).
- **Current grinds, the ship pool and the spin.** These have no picture, so a short strip of the same sky sits behind the heading, with its horizon at
  78 px and 30 px of ground (Tanks) or sea (Warships). It stays put while the cards take turns.
- **Spin.** Names scroll as now, below the strip. The one it lands on turns amber.
- **Bottom bar and Tonight.** New colours. No grid. "4 won · 2 lost" and the W/L boxes keep their sizes.
- **Start of a stream.** Before the first battle the bar shows the second handle, as now, and Tonight shows the last stream.
  The top right shows [the month's most played ship or tank](#top-this-month).
- **Side panel when chat is quiet.** New colours only.

### Placing the picture
The mock-ups used trimmed pictures. The real ones have empty space round them, so placing them by their edges would leave ships and tanks hovering:

| Pictures | What's under the ship or tank | How to place it |
|---|---|---|
| Ships (150 checked, 870×512) | 7% empty, then the underwater hull | Waterline at 15% of the ship's own height, from its lowest solid point |
| Tanks (80 of 1,216 checked, 600×450) | 4% to 21% empty, often with the picture's own see-through shadow | Tracks at the lowest row that's nearly solid (alpha over 245), not the shadow. Cut the shadow off 12 px below |

Built in `live/web/scene.js`. Each picture is fetched once, measured in the page and kept (the latest 24). Tank pictures come from our own server, and Wargaming's
picture host allows it too. The fetch starts as soon as the card is made, not when it's drawn, so a card made while OBS has the port hidden is ready when it shows. If measuring fails: a ship's waterline is 19% up the full picture (14% to 21% across those 150), a tank's tracks 13%.

The sea is drawn twice, behind the ship and in front of its hull, from the same drawing. With no picture, the empty scene still shows.

## In battle

### Battle widget
**Built 29 December** in `live/web/widget.js` (`night`, `fitNight`). Jack, 29 December: the first version was "both compressed and empty", with the slash too close to the name. He then dropped the W/L count and
asked for a shallower slash that cleanly divides the ship or tank from the topic. It stays 430×150:

| Line | Left | Right | Size |
|---|---|---|---|
| 1 | Mode and map: "Random · Islands of Ice" | "Battle 7" | 20 px (17 today) |
| 2 | Ship or tank name | | 38 px (35 today) |
| 3 | "Tier X destroyer · Europe" | | 20 px (17 today) |
| slash | 113 px down on the left, 102 px on the right, 3 px thick | | |
| 4, on `#241858` | Stream topic, or the Tanks grind | | 19.5 px on one line (18 today), 24 px if short |

- No text touches the slash: about 6 px clear on each side.
- **Too long?** Line 1 uses today's order: drop the mode, then keep only the map. Line 3 drops the nation, then shrinks. The name shrinks. "Battle 3 of 10"
  keeps its place and the map gives way.
- **Topic too long for one line:** it goes on two at 17.5 px. To make room the slash rises to 101 px on the left (90 on the right), the name drops to
  33 px and lines 1 and 3 to 19. Tried with 61 letters (the limit is 60) and the longest ship name: it fits.
- **Grind (Tanks):** "to Emil I", a bar and "44%". A new choice under Bottom section, off unless Jack picks it. Falls back to the topic
  when the tank has no grind, its XP isn't known or Jack has hidden it. It works in every look, and says "Emil II ready to research" when the XP is there.
  The tank needn't be one of the four in Current grinds: the app sends it as `live.grinds.now`.
- With a line unticked, or no bottom section, the panel gets shorter. The older Synthwave battle style keeps its own layout.
- The text lines up by its letters here too (`Scene.align`).
- The Dashboard's tick boxes keep working. With the bottom section hidden, the slash goes too.

### Battle chat and predictions
**Built 29 December.**
- Square bubbles in the over-game panel colour. YouTube and Twitch name colours stay.
- Prediction: `win` and `loss` in amber, the split bar in the win and loss colours.

### Chaos
**Built 29 December** in `live/web/chaos.css` and `chaos.js`. `live/server.py` adds them to the page, only in the live app.
- The reel, vote, effect cards and status labels keep their places and sizes. The neon, slanted boxes and capitals go; plain square
  panels with a `#241858` label strip ("Chaos roll", "Chat vote · 0:14").
- Vote numbers amber, vote bars `#4a3a94`, timer bars lilac. The result turns amber when it lands. No slash.
- The covers over the game (`masks.html`) don't change.
- Effect names are written in capitals in `chaos/profiles/wows.toml`. The page puts them in sentence case, in this look only: the file also feeds chat messages.
- The timer no longer blinks in its last 5 seconds, and the reel doesn't flash when it lands.
- In every look, a vote with two choices now says "1 or 2", not "1, 2 or 3".

### Alerts wait for chaos
The reel and the alerts share the top centre of the screen. Agreed with Jack: **an alert waits until the vote or roll is over.**
**Built 29 December**, in every look.

- `live/app.py` tells the queue before `self.alerts.tick()`, as it does with `alerts.away`: hold while `ctrl.vote` or `ctrl.wheel.pending`
  is set, and for 5 seconds after a roll lands (the reel stays up for 4.5).
- `Alerts.tick()` still takes down a finished card and makes voices while held. It only skips picking the next card.
- Usual wait: about 30 seconds (20 to vote, 4 to spin, 5 to read). **Pausing chaos freezes a vote**, so a paused vote must not hold alerts, and no
  alert is held for more than 60 seconds. The minute is each alert's own and starts again with the next vote, so a vote set longer than about 50 seconds can still have an alert come up over it.
- Only the battle scene has chaos on it, so alerts don't wait in port or on the full-screen scenes. If the app doesn't know the scene, they wait.
- An alert already up is never cut off. The random timer waits for it to finish. If Jack starts a roll by hand, it goes ahead.
- Tanks has no chaos, so nothing waits there. The Alerts tab says "Waiting for chaos".

## Last battle for Warships
**Built 29 December.** Before that only Tanks had this card. Jack asked on 29 December for the same in Warships: back in port, the top right shows the last battle until the next
spin. `13-overlay-panels.md` had the idea on 11 December, but it was never built.

- **Layout.** The ship card's own scene and sizes. "Last battle · Islands of Ice" and Win, Loss or Draw; the name; "Tier X · Destroyer" with
  "Survived" or "Sunk" at the right; the ship on the sea; then damage, kills, spotting and potential, shortened as in Tonight ("84k", "1.4m").
- **Where it comes from.** `battle["replay"]`, which already has all of these, and the ship's own picture. No new reading of the game. Never XP or
  credits (`11-replays.md`), and nothing about other players.
- **When.** The app already clears the spun ship as a battle ends (`_end_battle` in `live/app.py`). The card takes that gap: 30 seconds, then
  [turns with the other cards](#what-the-corner-shows-between-battles). A spin takes the corner at once.
- **"My pick" too.** There it takes turns with the other cards. A ship from a spin keeps the corner until its battle's numbers are in, then it's
  cleared, unless he has spun again by then.
- **Left early.** The numbers show straight away without Win or Loss. The word fills in when Wargaming's stats have it.
- **No replay, or it can't be read** (replays off, or a patch before the definitions are extracted again): no card, and
  [Top this month](#top-this-month) stands in. A single missing number is left out, never shown as 0.
- Like Tanks: tonight's battles only (`CARD_HOURS`), and results that arrive during a battle wait until it's over.
- An older battle never shows as "Last battle" when a later one's replay couldn't be read, or isn't in yet.
- Both games share `_queue_cards` and `_battle_card` in `live/app.py` and `battleCard` in `elements.js`. It works in every look.

## Top this month
**Built 29 December.** Jack's idea, 29 December: at the start of a stream there's no spin and no last battle, so the top right shows the ship or tank he has played most this month.

- **Layout.** The ship card's scene and sizes, with "Top this month" as the heading. Then battles, average damage, kills and best damage, all for this month.
- **When.** From the start of a stream, in both games, then as one of [the cards that take turns](#what-the-corner-shows-between-battles). A spin takes the corner at once.
- **First days of a month.** It needs a ship or tank with 3 battles (`MIN_BATTLES`). Until then it shows the month before, "Top in November". With neither,
  the corner is as it is today. A tie goes to the one played last.
- **Where it comes from.** The replays. `replay_stats` in `live/app.py` already counts battles by ship each month.
  - Tanks: the results are in each replay's opening blocks. All 148 replays on this PC took 0.3 seconds.
  - Warships: read the top ship's replays with `read_results`, about 0.3 seconds each. Do it in the background, once per file, and keep the results in
    `data/live/`: after a patch the older replays can't be read until the definitions match again.
- **Battles counts every replay. The other three use the ones that could be read**, so with none read, only the battles show.
- **No win rate.** Jack left 4 of the 11 battles early in December's top ship, and those replays don't say who won. Leaving them out would give a wrong figure.
  Wargaming's own monthly change would need a reading from the start of the month, and the stats on this PC start on 5 December.
- Random and ranked battles as set under Replays, on stream or off. The side panel's "Most played" list stays: it shows the rest of the ranking.
- Works in Combined too.

## What the corner shows between battles
**Built 29 December.** `live/corner.py` picks the cards and reads the month, the app sends them as `live.corner`, and every
page works out whose turn it is from the clock (`cornerTurn` in `elements.js`).

Jack asked on 29 December for the corner to go round a few cards. He left out "Gathering dust" and "One to beat": he has too many vehicles for them to be useful.

| Turn | Card | Shows when | Seconds |
|---|---|---|---|
| 1 | Last battle | There is one tonight | 30 |
| 2 | Best battle tonight, by damage | 2 battles or more, and it wasn't the last one | 15 |
| 3 | Best performer this month | A ship or tank has 5 battles this month and a typical figure | 5 |
| 4 | Top this month | It isn't the same vehicle as the best performer | 5 |

- A soft fade between them. A new result starts the round again. A spin takes the corner at once.
- Jack saw it running on 29 December and asked for the two monthly cards to be short, with more time for the rest. They were 15 seconds each, and Last battle and Current grinds 20.
- When two results come close together, the second still waits 20 seconds.
- **Tanks:** Current grinds keeps its place, for 30 seconds after Last battle. **Warships:** the ship pool or "In port", for 30 seconds, shows unless there are two cards
  or more besides the monthly ones. So those two never just swap with each other. Each card has its own tick in the Dashboard, under On stream between battles (`settings.corner`).
- Only for a vehicle he's **above** the typical figure in: with none, Best performer sits out. "Best this month" waits until 95% of the month's replays are read.
- **Best performer** compares his average damage this month with what's typical in that ship or tank, "+50% vs typical", from `damage.json`, which predictions
  already use. Plain damage would nearly always pick a big battleship. In December that gives Sejong (+50%, 8 battles) and KV-1 (+70%, 8 battles).
  Some tanks have no typical figure (HWK 40, Victorious and three others he has played 5 times), so they can't win.
- **Warships needs every replay this month**, not only the top ship's. `MonthReader` reads them in the background, one at a time, never
  during a battle: about 30 seconds for 121 the first time. The numbers are kept in `data/live/ship-results.json`. Tanks took 1.6 seconds and needs no copy.

### When the last battle was the best
"Last battle (best this month)" or "(best tonight)", with the words in brackets in amber. The map moves to the second line in place of the class.

- By damage, and only if it beats the old best: equalling it doesn't count. The month wins over tonight. Tonight needs 3 battles and the month 5, or the first
  battle would always be a best.
- Best battle tonight sits out that round, so nothing shows twice.

### Badges
A small tag in the sky under the second line, on Last battle and Best battle tonight. Amber for the best grade, lilac for the rest. Our own medal, not the games' pictures.
It sits at 26 px from the left and 162 px down, 34 px high.

- **Tanks:** `mastery` in the replay: 3rd, 2nd, 1st Class, Ace Tanker. 56 of 145 battles in December had one, 1 of them an Ace.
- **Warships** (`live/replays/badges.py`): Expert, then Grade I to Grade III, only in random battles at Tier V and up. The replay has no badge. I compared every number in 118 finished December battles with Wargaming's list and none matched.
  Wargaming's `ships/badges` gives only the best badge on each ship (`top_grade_class`, 1 to 4). So read it after a battle and show the badge when it's **better than before**.
  Earning the same one again can't be seen.
  - Only when he has played that ship once since the last reading. The first reading ever shows nothing.
  - It arrives with Wargaming's stats, so it may fill in late. How late isn't known yet.
  - 1 is Expert: Jack checked Friedrich Carl in the game on 29 December. 6 of his 81 ships have it. In those, a badge never shows.
  - The app reads it as the battle starts, then every 30 seconds once it's over, until a better one comes or 30 minutes after the battle began.
    If the next battle in the same ship is under way by then, a new badge still goes to the one before.
  - Never while there's doubt: two battles in the ship since the last reading, a first reading that came too late, or no answer. If the badges can't be read, results still come.
  - In the other looks a wide ship is drawn a little smaller beside a badge, so its mast stays clear.

## Extras, once the look works in OBS
Jack said yes to all three on 29 December. They're step 8 below, so they don't hold up the look.

### Eight skies through the stream
The first sky lasts 30 minutes, to cover the intro and setting up. After that each one lasts 15 minutes, the first one too when it comes round again
(Jack, 29 December). So the first day and night takes 2 hours 15, and every one after it 2 hours. No sun or moon in any of them, sunrise and golden
hour included.

| From | Sky, top to bottom | Hills, back to front | Sea | Ground | Ripples | Stars | Lighter labels |
|---|---|---|---|---|---|---|---|
| 0:00 Just after sunset | `#0b0724`, `#180e40` at 50%, `#301a50` at 86%, `#623454` | `#2b1b54`, `#1d1345`, `#130d33` | `#452a5e`, `#21164b` | `#523258`, `#2a1a49` | `#c79aae` | 4 |  |
| 0:30 Dusk | as under Colours | | | | | 7 | |
| 0:45 Deep night | `#050417`, `#0a0a2b` at 50%, `#171a48` | `#1c1f52`, `#141640`, `#0d0e2d` | `#232a66`, `#131540` | `#2b2b57`, `#191a3e` | `#a9b4ee` | 16 |  |
| 1:00 First light | `#090a28`, `#11153e` at 50%, `#1b2752` at 86%, `#34496c` | `#1c2754`, `#141b43`, `#0e1333` | `#2b3c6c`, `#18204c` | `#323b63`, `#1e2347` | `#a4bfe0` | 3 |  |
| 1:15 Sunrise | `#0d1033`, `#1a1f52` at 50%, `#3b3868` at 86%, `#87606c` | `#33305f`, `#25244e`, `#191a3d` | `#4a4470`, `#23224f` | `#4f4466`, `#2a274c` | `#e0b4b8` | none | `#cbc4ea` |
| 1:30 Daylight | `#0d2550`, `#1a4475` at 50%, `#38779f` at 86%, `#7fb4c6` | `#2f6187`, `#214b72`, `#163659` | `#336f95`, `#193a64` | `#526377`, `#283651` | `#b4d8e8` | none | `#d6d2f0` |
| 1:45 Late afternoon | `#111f4a`, `#284070` at 50%, `#6a6880` at 86%, `#c0966f` | `#4d5074`, `#383d61`, `#262c4d` | `#565f80`, `#28335c` | `#66586a`, `#352e50` | `#e4c9a6` | none | `#d2cbea` |
| 2:00 Golden hour | `#110b32`, `#271645` at 50%, `#4f2850` at 86%, `#9a5349` | `#3a2150`, `#2a1843`, `#1b1036` | `#5c3557`, `#2a1a49` | `#5f3a50`, `#311d48` | `#ecb48e` | none | `#c8bbe4` |

- The app already reads how long OBS has been streaming (`outputDuration` in `live/monitor.py`). Not streaming, or not known: Dusk.
- Which sky, from the minutes streamed: the first under 30, then `(1 + (minutes - 30) // 15) % 8`, counting from 0.
- **It only changes while a battle is on**, when the port isn't on screen. Never while someone's looking at it. Every card uses the same sky.
- Always show the sky for the time now. After a long battle or a long wait in port that can skip one, which is fine: don't play catch-up.
- Preview gets a way to pick each sky.
- Of Jack's 20 recorded live streams, 12 passed two hours, which is when the eighth sky is due.
- Checked: labels measure at least 5.1:1 on every sky. The four brighter ones use a lighter label colour, on the sky only.
- Checked: how much of a ship's outline is lost, over 150 ships. A typical one loses 7% at deep night and 9% at dusk, 13 to 14% just after sunset and at first
  light, 18 to 19% at golden hour and sunrise, and 23% in daylight and late afternoon. A very dark battleship still reads on all eight. (Counted differently from the 14% and
  24% under Tried and dropped, so don't compare them.)
- Daylight, the brightest, came through the compression test at 6,000 and 3,500 kbps with no banding.
- Every sky is duller than the alert closest to it. They're side by side on the board.

### A faint tint on the background
The port's background follows the sky, faintly. Jack picked this on 29 December from three versions on the board.

| Sky | Panels | Behind everything | Game's frame |
|---|---|---|---|
| Just after sunset | `#190d2d` | `#0c0716` | `#311f52` |
| Dusk | as under Colours | | |
| Deep night | `#0d0c2b` | `#050513` | `#211f51` |
| First light | `#0d1130` | `#060918` | `#1e2657` |
| Sunrise | `#121232` | `#090a19` | `#262659` |
| Daylight | `#061733` | `#050d1b` | `#112d5b` |
| Late afternoon | `#0d1433` | `#070b1a` | `#1d295a` |
| Golden hour | `#1d0d2b` | `#0e0716` | `#381e4f` |

- Only the colour leans. The panels stay about as dark as now, flat and plain, so text reads as it does today: labels measure at least 8.8:1, against 9.1 with no tint.
- **Port only.** The battle widget keeps its indigo, as it's on screen when the sky changes.
- Everything in port changes together with the card's sky, from the same value: backdrop, frame, ship card, chat, bottom bar and Tonight. The bottom of the card's sea or ground fades into the tinted panel.
- Daylight and golden hour stayed clean in the compression test at 3,500 kbps.
- A full match was drawn too. The text stays readable (labels at least 6.8:1), but in daylight the panels brighten enough to pull the eye from the game and the card.

### The glide
When a **different** ship or tank comes up, the old card fades out (0.16 seconds). Then the new one slides in and stops, 1.1 seconds, slowing all the way:
ships 56 px from the left, tanks 48 px from the right. The words fade in where they are. The sky, sea, ripples and ground never move.

- Not for the same ship again, nor each time Last battle and Current grinds take turns.
- The change can land before the port is back on screen, so the glide waits until the scene is showing.
- The old card has to go first: crossing over put two names on top of each other.
- No glide when the computer is set to reduce motion.
- It came through the compression test at 6,000 and 3,500 kbps: a little soft for the first few frames, clean once it settles.

## How to build it
Start a new branch, `codex/overlay-nightfall`, **from `codex/read-aloud`**: the new alerts aren't on `main`.
That branch was pushed to GitHub on 29 December.

**It's a fourth choice in `settings.look`, not a replacement.** It became the default on 29 December, once Jack had streamed with it. The other looks are still in
Preview → Look, and a look that's already saved is kept.

**Trap:** a lot of today's layout is tied to the word "combined". A separate style would lose it: the card sizes in `look.css`, the lettered W/L boxes and the
second handle before the first battle (`topic` in `elements.js`), and the chat name colours. So `nightfall` keeps the `look-combined`
class and adds `look-nightfall` on top, and `look.js` gets one helper for the check in `elements.js`.

| File | Change |
|---|---|
| `live/app.py` | `nightfall` in `LOOK_CHOICES` (style and backdrop). `grind` in `WIDGET_FOOTERS`. Hold alerts for chaos |
| `live/web/look.js` | The backdrop colour, both classes, the helper |
| `live/web/look.css` | A `.look-nightfall` block: colours first, then the pieces. Nothing in the Combined block changes |
| `live/web/scene.js` (new) | The sky, sea and ground, placing the picture, lining up the text. Does nothing in the other looks |
| `live/web/elements.js`, `elements.css` | Sky, hills, sea and ground on the cards; picture placing; prediction and W/L colours. Several colours are typed in, not variables (`.predict strong`, `.predict .split`, `.last .track i`, `.shipcard.last .res`, the chat bubbles) |
| `live/web/widget.js`, `widget.css` | The four-line layout, for this look only. The other looks draw what they draw now |
| `live/web/preview.html` | A Nightfall button that also sets its font and backdrop, as Combined's does |
| `live/web/dashboard.html` | The grind choice, "Waiting for chaos" |
| `chaos/web/overlay.html` | The wording for this look. It keeps the old style when chaos runs by itself |
| `live/web/chaos.css`, `chaos.js` (new), `live/server.py` | Nightfall's styles for that page, and the look read from the feed |
| `chaos/controller.py`, `live/alerts.py` | The random timer waits for an alert, and alerts wait for chaos |

`look.css` also loads on the full-screen scenes (Starting soon, Be right back, Stream ending) and the Dashboard's widget sample. The scenes keep Jack's
artwork: check they look the same.

### Order
Each step can be tried in Preview or a throwaway app, and stream is untouched until Jack picks the look.

1. **The choice. Built 29 December.** Setting, classes, colours, square corners, Preview button. Combined, Soft and Flat look exactly as before.
   In Preview the port, the widget and battle chat have their colours.
2. **Port. Built 29 December.** Ship card with its sea, bottom bar, Tonight, chat panel, the spin and ship pool.
3. **Garage. Built 29 December.** Current grinds and both kinds of Last battle.
   Preview's made-up ship has no picture and it has no Tanks scenes, so it shows an empty sea and no garage.
4. **The new cards**, in every look. **Built 29 December**, the Warships badges last, once Jack had checked Friedrich Carl in the game.
   Preview's scenes don't have these cards. The real pages show Best performer and Top this month as soon as the app has read the month.
5. **Battle. Built 29 December.** Widget with the grind choice, battle chat, predictions.
6. **Chaos. Built 29 December.** The restyle, then alerts waiting, which works in every look.
7. **Jack tries it in OBS**, then on a stream. If he keeps it, make it the default in a separate change.
   **Done, 29 December: "i love nightfall on stream". It's now the default.** What he was asked to look at: his OBS (32.1.1, Chromium 127) supports all the CSS it uses. Offline, with the app run from this branch:
   - Port and garage: a real ship and tank on the card, a spin, the cards taking turns, a test alert beside the card.
   - Both battle scenes: the widget on a real map, chat, a prediction, the Tanks grind choice.
   - Warships battle scene: a chaos roll with a test alert straight after it. The alert should wait.
   - Then a stream: is the small text readable on a phone, and does the game still catch the eye first?
8. **Extras: the eight skies, the faint tint and the glide. Built 29 December.** Not tried in OBS yet.
   - `live/sky.py` has the timing, and `_move_sky` in `live/app.py` holds a change until the port is off screen: OBS's scene decides, or the game where the scene isn't one Jack picked.
     Starting or stopping the stream is the one change that doesn't wait. It needs "follow OBS" on, which it is.
   - Each sky is a block of colours in `look.css`, `html.look-nightfall[data-sky="…"]`. `look.js` has their names, order and backdrops.
   - The pages between battles lean with the sky. The battle pages, chaos and alerts don't.
   - The glide is `Scene.glide`. New means a spun ship or a new Last battle in a different ship or tank from the last one that came up. If OBS has the scene hidden, it waits, then lets OBS's own fade go first.
   - Preview → Look → Sky shows each one, for Nightfall only.

## Tests
**Python and Ruff:** the new choices save and wrong ones are refused; old settings files still load; alerts wait for a vote and a roll, go
out afterwards, aren't held by a paused vote or past 60 seconds, and a card already up isn't cut off; a random roll waits for an alert.

**By eye, against the board, at the real source sizes:**
- Card edges at 4 times the size: names starting with L, V, S, Š and a digit, all within half a pixel.
- Every sky: all eight in order, back to the first at 2 hours 15 and for 15 minutes only, the background changing with the card, no change while the port is showing, Dusk when OBS isn't streaming.
- The glide: a new ship and a new tank, the same ship again (no glide), cards taking turns (no glide), coming back from a battle, reduced motion.
- Combined, Soft and Flat before and after: no difference.
- Ships: Småland, Prinz Eitel Friedrich, a very dark battleship, a carrier, no picture. Tanks: a light tank, a long gun, the Victorious (its
  picture has a long shadow), no picture. Nothing hovers.
- Widget: longest names and map, "Battle 3 of 10", no topic, a 60-letter topic, each bottom section, everything unticked.
- Last battle in Warships: win, loss, draw, sunk, left early with the result arriving later, no replay, a number missing, a spin starting while it's up,
  "My pick", two results at once.
- Top this month: both games, the 1st of a month, a tie, no replays, replays that can't be read, a spin starting while it's up, the first battle ending.
- The turns: 0, 1, 2 and 3 battles tonight, best performer and top the same ship, cards unticked, a new result part way round, a spin part way round.
- Bests and badges: the longest guns and tallest masts clear of the badge, best tonight, best this month, both, a tie, each Tanks badge, a better Warships badge, the same one again, one that arrives late.
- Cards: a loss, a draw, a grind ready to research, a tank with no grind.
- A follow alert and a sub alert over the port and a battle; a prediction on a bright map; nobody in chat.
- Phones: 800 px and 400 px wide. At 400 px, the alert name, ship name and win/loss colours should come across. The small text won't.

Preview's scenes are Warships only and have no alerts, so check Tanks and alerts in a throwaway app with pretend events, as before.

**Only Jack can check:** OBS, beside a real game, and on a stream.

## Tried and dropped
- **A mountain landscape along the bottom bar.** It went lumpy under stream compression even at 6,000 kbps, and Jack didn't like it.
- **A light edge round dark ships.** It looked fuzzy. The darker sky does the job: a typical ship loses 14% of its outline against it, 24%
  against the first version.
- **A slash behind the ship and tank.** Jack preferred a sea and the ground.
- **Tonight's W/L on the battle widget.** Not needed there: the bottom bar has it.
- **Credits above the XP** on Last battle. Jack tried them on 29 December and preferred just the XP, in line with the class.
- **Violet bars.** Jack worried they'd be hard to see on purple. They measured 6:1 on the panels against amber's 9 to 11:1, with and without simulated
  colour blindness, and looked closer to the win blue.
- **A 22 px topic on two lines, without the "Tier X destroyer" line.** Bigger text, but it left the widget half empty.

The sky, sea and ground held up in the same compression test at 6,000 and 3,500 kbps, ripples included. It used recorded footage on this PC, not a
real broadcast. The built widget, battle chat, prediction and chaos display also stayed sharp at both, in a 5-second Tanks clip.

## Still to decide
- The name. "Nightfall" unless Jack has a better one.
- Whether the ship banner (`selector/web/banner.html`) and the older Synthwave battle style are worth restyling. Neither is on stream now, so they're left out.
