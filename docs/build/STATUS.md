# Status

## Everything up to Nightfall is on `main` · 29 December 2026 Taipei

Jack asked for `codex/overlay-nightfall` to be merged into `main`, all of it: the Live app's work since T1 (Tanks, grinds, chat commands, predictions, supporters, votes, alerts,
read-aloud, Nightfall) and Studio M1 to M5. Where an entry below says "not merged", it was true when it was written.

- **Studio's Windows checks for M1 to M5 are still open.** Jack chose to merge with them left to do. They're the unticked boxes in the [roadmap](../STUDIO-ROADMAP.md).
- **Nothing was deployed.** The server is updated by hand and stays on the revisions given below.
- **Next** · Start new work from `main`. On the next stream: the skies, the glide, a Warships badge, a Ko-fi test tip. Then the Studio checks.

## Live overlay handover · a new look to match the alerts · 29 December 2026 Taipei

Planned with Jack from mock-ups. Plan: [Nightfall](16-overlay-look.md). **All 8 steps are built** on `codex/overlay-nightfall`, Warships badges
included. Jack has streamed with steps 1 to 6 and loves it, so Nightfall is now the default look. The skies, tint and glide came after that stream: he hasn't seen them running yet.

- **Look** · Dark indigo panels and square corners. On the port card, ships float on a dusk sea and tanks stand on dark ground.
  The sun, bright pink and big skies stay with the alerts.
- **Battle widget** · Same size, bigger text, plus the battle number. A shallow slash divides the ship or tank from the topic.
- **Chaos** · Restyled to match, in Nightfall only. **In every look**, alerts now wait until a vote or roll is over, as they share the same spot: 60 seconds at most, and only in the battle scene.
  The random timer waits for an alert that's up. A roll Jack starts goes ahead. The Alerts tab says "Waiting for chaos".
- **Switching** · Preview → Look has all four. Nightfall is the default for a new setup, and a look that's already saved is kept.
- **Bars** · Amber, matching the spin result. Blue is kept for wins.
- **Skies** · Eight, from just after sunset through the night and the next day: 30 minutes for the first, then 15 each, and round again. The port's background leans faintly to match.
  It only changes while the port is off screen. Dusk when OBS isn't streaming. Preview → Look → Sky shows each one. New files: `live/sky.py`, `tests/test_sky.py`.
- **Glide** · A new ship or tank slides in once and stops. Not for the same one again, nor when the cards take turns.
- **New cards, in every look** · Last battle for Warships, in the top right between a battle and the next spin, like the one in Tanks.
  In both games it takes turns with Best battle tonight, Best performer this month and Top this month. "Last battle (best this month)" and a badge mark a good one.
  The Warships badge comes from Wargaming, so it fills in after the battle, and only when it's better than the one he had in that ship. New files: `live/replays/badges.py`, `tests/test_badges.py`.
  Seconds each, as Jack asked after seeing it: Last battle, Current grinds and the ship pool 30, Best battle tonight 15, the two monthly cards 5.
  Each has a tick in the Dashboard, under On stream between battles. **They're on in Combined too, so the stream shows them as soon as this branch runs.**
  New files: `live/corner.py`, `tests/test_corner.py`, and `data/live/ship-results.json` (not in git).
- **Dropped** · A landscape along the bottom bar, a slash on the port card, and W/L on the widget.

**Tests** · 861 Python tests, 10 page tests (`node --test tests/*.cjs`) and Ruff pass. The port and garage cards match the board, with 8 ships, 9 tanks, missing and
unreadable pictures, four grinds, a draw, a spin part way through and odd source sizes. Text edges are within half a pixel. 35 pictures of Combined, Soft and Flat, before and after, in both games: no difference. In a throwaway app: every look
switched in Preview, Nightfall saved, still there after a restart. Not tried in OBS or beside a real game.

**Fixed in every look** · Long tank names were cut off in the small line under a grind bar. It now uses shorter words ("Ready: Conqueror Gun Carriage"), then smaller text.
All 1,050 names in the game's list fit on Last battle and Current grinds.

**Trap** · Once Nightfall is saved as the stream's look, an app started from a branch without it draws a mix that's closest to Flat. Pick Combined there.

**Tests, step 4** · 883 Python tests, 10 page tests and Ruff pass. The cards match the board in Nightfall and were checked in Combined, Soft and Flat: win, loss, draw, left early,
missing numbers, long names and maps, each kind of badge, long guns. In a throwaway app with his real replays (read only): December's figures in both games, pretend battles, the Dashboard's
ticks, and a change of turn. Copies of his saved games load, with all 54 past battles. The older looks are otherwise the same, except that long headings in Soft and Flat now shrink to fit. Not tried in OBS or beside a real game.

**Battle widget** · In Nightfall, a shallow slash splits the ship or tank from the topic, with the battle number at the top right.
In every look, Dashboard → In-game widget → Bottom section has a new choice, **Tanks grind**: XP towards the next tank, or the topic when there's no grind to show. Off unless picked.

**Tests, step 5** · 884 Python tests, 15 page tests and Ruff pass. 28 widget cases (longest names, maps and topics, ticks off, each kind of grind) fit with nothing cut off, in Nightfall, Combined, Soft, Flat
and Synthwave. Those cases are pixel for pixel the same as before in the older looks, apart from the new choice. The Dashboard's example and saving were checked in a throwaway app. Not tried in OBS or beside a real game.

**Tests, step 6** · 891 Python tests, 15 page tests and Ruff pass. The chaos display was checked in Nightfall in four fonts: votes with two and three choices, rolls, the longest names, three effects, paused, dry run and killed.
In the older looks it's the same as before, apart from "1 or 2". In a throwaway app: a whole vote and roll with an alert waiting, which came up 5 seconds after the roll landed, and a change of look part way.
Not tried in OBS or beside a real game.

**Ready for step 7** · Jack's OBS (32.1.1, Chromium 127) supports all the CSS it uses. The widget, battle chat, prediction and chaos display stayed sharp in a stream-compression test at 6,000 and 3,500 kbps.

**Amounts on alerts** · A Ko-fi tip or monthly payment now always shows how much ("£5. Repair bill sorted. Thanks."), in every look, also when the name is private. Super Chats and Super Stickers do too ("£5. Thank you very much."). Jack asked for both on 29 December.
910 Python tests, 15 page tests and Ruff pass. Not tried with a real one of either. Streamer.bot's docs give YouTube's raw fields, but for Ko-fi only the names `amount` and `currency`: Ko-fi's own test tip would show it.

**Tests, step 8** · 930 Python tests, 17 page tests and Ruff pass. Every sky was photographed with a very dark battleship and a tank, and the battle pages are identical in daylight and at dusk. 37 pictures of all four looks at dusk, before and after:
no difference. The glide was filmed for a new ship, a new tank, a spin, the same ship again, cards taking turns, after a battle, a hidden scene and reduced motion. The drawings passed the stream-compression test earlier; the built pages
haven't been through it. Not tried in OBS or on a stream.

**Tests, Warships badges** · 946 Python tests, 17 page tests and Ruff pass. All four grades were drawn on the cards, in all four looks between them, with a wide ship and a carrier; 12 cards without a Warships badge are the same as before.
Wargaming's real list gives Friedrich Carl the top grade, which Jack says is Expert in the game. **Not seen yet: a badge arriving after a real battle**, so how long Wargaming takes isn't known.

**Next** · Jack restarts the Live app and streams with the skies, tint, glide and badges. Merged into `main` on 29 December.
Preview has no ship picture, Tanks scenes or new cards, so the sea is empty there.

## Live alerts handover · messages read out · 29 December 2026 Taipei

On `codex/read-aloud`, on top of `codex/live-alerts`. Not merged or deployed. Jack tried it on 29 December and says it works great. Details: [Reading messages out](15-read-aloud.md).

- **What's read** · Resubs, bits from 100 up, Super Chats, YouTube member milestones and public Ko-fi tips. Bits, Super Chats and
  milestones now show their message on the card too.
- **Voice** · Kokoro's George, Jack's pick from samples. Made on his PC, in a process of its own. Windows George if that fails.
- **Safety** · Messages go out by themselves: Jack turned Ask me first off (29 December, after the commit). A list of slurs in
  `data/live/alert-words.txt` (194, not in git) holds a message, shows a name as "Someone", and keeps chat and thank-yous off the
  side panel. Swearing is allowed. A ban, timeout or deleted message takes it away. Nothing is read on
  the full-screen scenes. Ctrl+Alt+Backspace skips.
- **New files** · `live/voice.py`, `live/aloud.py`, `tests/test_read_aloud.py`, and Kokoro's two files in `data/voice/` (not in git).

**Tests** · 858 Python tests and Ruff passed. In a throwaway app with the real voice and pretend events: allow, hold on a listed
word, skip mid-sentence, the box to hear any text, the word list, and one page speaking at a time, with the dashboard open and
closed. A listed name on a card and in the thank-yous, and listed chat on the side panel. George started 2.8 seconds in, as planned, and took 0.9 to 3.6 seconds to make. **Not tested: OBS, beside a game, the
hotkey in a game, how loud it is next to the mic, or real bits, Super Chats, milestones and Ko-fi tips.**

**Next** · Jack restarts Live and tries the Resubs, Bits and Ko-fi test buttons with OBS and a game open. Then a real stream,
adding to the banned words anything that gets through. Neither site bans read-out messages, but Jack answers for them ([their rules](15-read-aloud.md#the-sites-rules-read-29-december-2026)).

## Live alerts handover · the new look, and Ko-fi tips · 29 December 2026 Taipei

On `codex/live-alerts` with the work below. Not merged. Details:
[Alerts](08-audience-and-chat-bingo.md#alerts-on-stream-built-27-december-2026).

- **Look** · Jack's pick from mockups: a card cut along the horizon of his own artwork, the sun breaking out of it, and a
  different sky for each kind of event. Drawn by the new `live/web/alertcard.js` in the same OBS source.
- **Ko-fi** · Tips, monthly support, shop orders and commissions get a card too, so Ko-fi's own alert box can go. Never the
  amount. A tip's message shows if the payment is public, and turns off with the resub messages.
- **Wording** · Shorter, to fit bigger text: "Thank you. No returns." Tips say "Repair bill sorted", not coffee.
- **Sounds** · A blade as the card is cut, then a synthwave phrase for each sky (`live/web/alertsound.js`). Jack picked them from
  previews. They replace the old notes.
- **Twitch predictions** · The biggest winner gets a card if Streamer.bot passes names on, or it says how many were right.
- **A rush** · Subs and the rest are thanked one by one. With 5 of them waiting, or 20 follows, follows stop until it's quiet.
- **Queue** · The Alerts tab lists who's waiting, in order. Jack can show one next, hide its message, remove it, pause them all, or
  bring back any of the last 30. Never saved.

**Tests** · 777 Python tests and Ruff passed. In a throwaway app: a pretend Ko-fi tip, a private one and the longest
message and name, on the real overlay page at its OBS size; every test button; and the movement at 5, 10 and 12 seconds.
The sounds were measured (level, length, clicks) and their timing against the card checked on the overlay and the dashboard.
The queue in the browser, with pretend events: pause, carry on, let one through, hide a message, remove, a double click on Skip and
60 subs at once. Show again and Clear are covered by the Python tests only.
Jack tried it on 29 December and says it's all working. **Not confirmed: a real Ko-fi tip on the new card, a real broadcast, or
whether Streamer.bot names Twitch's winners.**

**Next** · Jack restarts Live, presses the test buttons on the Alerts tab with OBS open, sends Ko-fi's test tip, then hides
Ko-fi's own alert box in his seven OBS scenes. After the first real Twitch prediction, read `twitch_prediction_winner` in the
log.

## Live chat commands handover · !prime, !lurk, !build and a Prime reminder · 28 December 2026 Taipei

On `codex/live-alerts` with the work below. Not merged. Details:
[Chat commands](08-audience-and-chat-bingo.md#chat-commands-built-26-december-2026).

- **`!prime` and `!lurk`** · Saved in Jack's own commands, so they answer once Live starts. `!discord`, `!youtube` and
  `!schedule` already had replies.
- **Twitch only** · `!prime` and the Prime reminder, which goes second in the hourly reminders there. Any reply can now be for one
  chat, and the Commands tab has a box for Twitch-only reminders.
- **`!build`** · What's on the current ship or tank, and its captain or crew's skills. Warships comes from the battle's own file.
  Tanks needs version 1.1.0 of the XP mod, installed on 28 December in the game's and Aslain's folders; 1.0.0 is kept in
  `data/live/mod/previous/`.

**Tests** · 761 Python tests (12 new) and Ruff passed. The built mod ran in the game's own Python with a pretend garage.
The Warships reader got the build from the first 48 KB of all 130 of Jack's 15.11 replays (54 ships). The Commands tab was
checked and saved in the browser, in a throwaway app.
**Not tested: the new mod in the real game, !build during a real Warships battle, or any of these in real chat.**

**Next** · Jack restarts Live, then tries `!build` in the Tanks garage after a battle, and during a Warships battle.

## Live results and predictions handover · less clicking, easier bets · 28 December 2026 Taipei

Built after the stream of 27 December, on `codex/live-alerts` with the votes and alerts below. Not merged. Details:
[Late results](11-replays.md#results-that-come-late-built-28-december-2026) and
[Predictions](08-audience-and-chat-bingo.md#predictions-win-or-loss-and-damage-built-26-december-2026).

- **Results** · A finished Warships battle saves itself. One Jack leaves early gets its result from Wargaming's stats for
  that ship, even during the next battle. What Jack enters is never changed. Random battles only; when two battles in
  one ship can't be told apart, it's left to him.
- **Predictions** · YouTube viewers type `win` or `loss` to bet 100 points. 3 minutes instead of 60 seconds. A battle left
  early waits for its result while the next takes bets.
- **On stream** · A card at the top of the battle chat: the question, what to type, the countdown and the YouTube bets.
- **Twitch** · On 27 December only 3 of 19 opened. Streamer.bot's Cancel Active Prediction does nothing once betting has
  closed, so one stayed open and Twitch refused the rest. The app now cancels by ID, waits for Twitch before opening the
  next, tries three times, and says on the Predictions tab when one is stuck.
- **Battle chat** · Messages stay 2 minutes instead of 30 seconds, still the latest six.

**Tests** · 747 Python tests (16 new) and Ruff passed. The 15 Warships battles of 27 December from the log, with a pretend
Wargaming and Twitch: 15 of 15 results right with no clicks, every prediction settled, none refused by Twitch. When the
stats changed is real for 9 of the 15 and assumed for the others. The card and the tab in the browser, at the OBS size.
**Not tested: OBS, late results or bets on a real broadcast, and cancelling on real Twitch. Whether Streamer.bot's
prediction event carries the ID the cancel needs is a best guess: the log's `twitch_prediction` lines say (`has_id`).**

**Next** · In Streamer.bot, Jack sets `RW prediction open` to 180 seconds and replaces what's in `RW prediction cancel` with the code
on the Predictions tab (and updates `RW prediction damage`, if he uses it). Then he restarts Live and plays a battle he
leaves early.

## Live votes handover · ask both chats a question · 27 December 2026 Taipei

Built in the same working folder as the alerts below, on `codex/live-alerts`. Neither is merged. Details:
[Votes](08-audience-and-chat-bingo.md#votes-from-the-dashboard-built-27-december-2026).

- **Live tab, Votes** · Type a question and 2 to 9 options. It's posted in YouTube and Twitch chat, viewers type a number in
  either, and the combined count shows on the dashboard as it comes in. The result is posted in both.
- **Chaos** · While a vote is open, a chaos roll in chat mode picks at random instead of opening its own vote.
- **Nothing to set up** · It uses the Streamer.bot connection the chat commands already use. No new OBS source.
- **Bottom bar** · Its middle box was blank until the first battle ended. The YouTube handle now holds it, with Twitch and
  Ko-fi taking turns on the right; the results take over after battle one. Checked in the browser at its OBS size, not in OBS.

- **Bans and deleted messages** · Banning someone, timing them out, deleting their message or clearing chat on Twitch or YouTube
  now takes it off both chat boxes on stream. "Clear the chat from the stream" on the Live tab is the fallback. Jack's
  Streamer.bot accepted the new events; the ban itself was only seen with a pretend one. Streamer.bot doesn't document what
  it sends for a deleted YouTube message, so that one is a best guess.

**Tests** · 731 Python tests (49 new) and Ruff passed. One runs the real chat client against a pretend Streamer.bot. A
throwaway app in the browser with 16 pretend viewers: sending, the live count, posting it again, closing and the result.
**Not tested: a vote or a ban in Jack's real chats, or on a real broadcast.**

**Next** · Jack restarts Live and tries one vote with both chats open before going live.

## Live alerts handover · follows, subs, bits, raids and prediction winners · 27 December 2026 Taipei

`codex/live-alerts` starts at the XP mod, `ce3a9e8`. Not merged, nothing deployed. Details:
[Alerts](08-audience-and-chat-bingo.md#alerts-on-stream-built-27-december-2026).

- **Card** · One at a time under the battle timers, in every scene: follows, subs, gifts, bits, raids, YouTube members and Super
  Chats, and the biggest winner of a YouTube points prediction.
- **Alerts tab** · A switch for each kind, for messages and for sound, plus skip, clear and test buttons.
- **OBS** · One new source, `Overlay: alerts`, shared by every scene. "Add missing sources to OBS" adds it.

**Tests** · 682 Python tests (28 new) and Ruff passed. Jack's Streamer.bot 1.0.7 accepted the subscription to every event.
A throwaway app in the browser: the card at its OBS size with test and worst-case text, its sound called once, and the tab.
**Not tested: any real follow, sub, raid or Super Chat.**

**Sound (28 December)** · Jack heard nothing from the test buttons. OBS was playing it (a test raid peaked at -10 dB on
`Overlay: alerts`), but to the stream only: monitoring is off for that source and goes to his virtual cable. An open
dashboard now plays the sound of real and test alerts, and the overlay stays quiet for those, because OBS captures his
speakers. With no dashboard open, or one nobody has clicked, the overlay plays it as before. Checked in the browser with
two dashboards and the overlay open, and Jack confirmed it works on his PC. **Not tested: with a real alert.**

**Next** · Jack restarts Live, adds the source, and tries the test buttons with OBS open. Then a real broadcast.

## Live XP mod handover · exact XP from the garage · 27 December 2026 Taipei

`codex/live-xp-mod` starts at automatic grinds, `40a5650`. Not merged. The mod is in Jack's game folder and
Aslain's custom mods folder since 27 December. Details:
[World of Tanks mode](14-world-of-tanks.md#t3b-grind-cards-built-24-december-automatic-since-27-december-credit-targets-later).

- **Mod** · A small read-only mod saves the XP on every tank and everything researched, in the garage only.
- **App** · Uses that file when it's there, and the log and replays when it isn't. The Grinds box says when it last came.
- **Going for** · Every tank that leads to several has a menu in the Grinds box for which one it's working towards.

**Tests** · 654 Python tests (12 new) and Ruff passed. The built mod ran in the game's own Python 2.7 with a pretend game
around it. A copy of Jack's 37 records took a pretend garage file without changing a known total.
In Jack's real garage on 27 December it loaded without errors and saved 37 tanks and 3,956 researched items. The app had it
within a second, and all 37 totals match. Of 11 tanks with an exact figure in the log, 10 are the same, and the Škoda T 17
differs by exactly the battle played since.
Then a real KV-1 battle: 6,916 XP before, 12,850 in the replay, and 19,766 from the mod six seconds later and in the app. The
game's log had no figure for that battle, so the mod closed a real gap. Later that
night Jack researched the T-150 and KV-2 and played the Churchill I. Two KV-1 battles, a 4,704 XP bonus, 24,500 and 26,700 XP
for the tanks and 3,750 for a module end at 5,110 XP, the same in the mod and the app. The Churchill I appeared by itself with
24,437 XP, a 5,181 XP bonus included. **Not tested: a game update.**

The menu was tried in a throwaway app with Jack's data: the KV-1 went from the KV-1S to the T-150, on the card too.

**Next** · After the next game update, check that the mod still loads. Merge after the branches this builds on.

## Live automatic grinds handover · XP for every tank, and pins · 27 December 2026 Taipei

`codex/live-auto-grinds` starts at the supporters branch, `a0533e4`. Not
merged, nothing deployed. Details: [World of Tanks mode](14-world-of-tanks.md#t3b-grind-cards-built-24-december-automatic-since-27-december-credit-targets-later).

- **Why** · Of 20 battles in tech-tree tanks since 24 December, 10 moved no bar, because Jack hadn't added those tanks.
- **Every tank** · The app keeps the XP on each tank he plays, from the game's log and replays. Nothing to type. Battles
  played while the app is closed are added when it opens.
- **On stream** · Up to four: pinned tanks, then the ones he played last. The next tank and the module XP are worked out.
- **Not known yet** · No bar, only "XP earned lately", until the game logs the XP on that tank.
- **Dashboard** · Live tab, Grinds: Pin, Unpin, Hide, every other tank with its XP, and where each number comes from.
- **Files** · `data/live/grinds.json` has a new format. The old one is kept as `grinds-v1.json`; an older branch can't read
  the new one, so copy it back over `grinds.json` before going back.

**Tests** · 641 Python tests and Ruff passed. Run read-only on Jack's own game folder, with and without his old targets:
96 replays and 48 log lines gave 32 tanks, KV-1 at 6,916 XP with the KV-1S researched. Reading it all twice changed
nothing. A throwaway app in the browser: every button, and the card at its OBS size.
**Not tested: the running Windows app during a real battle, Wargaming's battle counts with the new records, or OBS.**

**Next** · Jack plays a few battles with this branch, one in a tank he hasn't pinned, and compares the XP with the garage.
The game mod has its own handover above.

## Live supporters handover · thank-yous, Ko-fi and donate reminders · 27 December 2026 Taipei

`codex/live-supporters` starts at the donate link, `3754de8`. Not merged, nothing deployed. Details:
[Supporters](08-audience-and-chat-bingo.md#supporters-ko-fi-tips-and-twitch-subs-built-27-december-2026).

- **Commands** · `!tip` and `!kofi` give the `!donate` reply.
- **Thank-yous** · Ko-fi tips in both chats, Twitch subs and gifts on Twitch. One switch on the Commands tab.
- **Side panel** · A "Thank you" page between battles: the last 30 days, newest first, no amounts.
- **Bottom bar** · Ko-fi takes turns with the YouTube and Twitch handles, which keep their size. Only the Ko-fi address is
  smaller, so it fits; its logo matches the others. The middle box is centred in both games, each heading over its number.
- **Reminders** · Twitch as well as YouTube, each on its own clock, in changing words. A tip starts the wait again.
- **Privacy** · Names only, for 30 days, on this PC. Private Ko-fi tips are never named. `PRIVACY.md` says so.

**Tests** · 633 Python tests (10 new) and Ruff passed. A throwaway app in the browser with pretend supporters: both
stream panels at their OBS sizes with long names, and the new dashboard controls.
Jack connected Ko-fi to Streamer.bot and sent Ko-fi's test tip on 27 December: "test tip worked from ko-fi, and the new
bar looks good". He didn't list each check. **Not tested: a real payment, a private tip, a real Twitch sub, or the donate
reminders in real chat.**

**Next** · Use it on a real broadcast. Merge after the predictions branch, which this builds on.

## Live predictions handover · win or loss, and damage · 26 December 2026 Taipei

`codex/live-predictions` starts at the chat commands, `342d24d`. Not merged, nothing deployed. Details:
[Predictions](08-audience-and-chat-bingo.md#predictions-win-or-loss-and-damage-built-26-december-2026).

- **Twitch** · Channel Points, through three Streamer.bot actions that Jack makes once, and a fourth for damage. The
  steps are on the tab.
- **Damage** · Over or under a number for the vehicle: Jack's average there, leaning on what players typically do when he
  has hardly played it. The tab has win or loss, damage, or taking turns. It settles when the replay is read.
- **YouTube** · Our own points: `!bet win 100`, `!points`, `!top`. A right answer doubles the bet.
- **Each battle** · Opens at the start, closes after 60 seconds, settles when the result is saved. A draw or no result
  gives the points back. One at a time: after leaving a Tanks battle early, the next opens once that result is in.
- **Dashboard** · New Predictions tab: the switch (off again after 12 hours), the two platforms, what's happening now,
  settling by hand, the points list and a check that Streamer.bot has the actions.
- **Donate link** · The `!donate` reply goes out in YouTube chat every 60 minutes while people are chatting. The switch
  and the minutes are on the Commands tab. Tips are on Ko-fi, with Ko-fi's own alert box in Jack's seven OBS scenes.
- **Privacy** · Points save a viewer's YouTube name and channel ID, only once they use `!bet` or `!points`, on this PC.
  Forgotten after 90 days. `PRIVACY.md` says so.

**Tests** · 623 Python tests (52 new) and Ruff passed. Against Jack's recorded battles, 14 of 28 in Warships and 3 of 10
in Tanks would have gone over their number. A throwaway app in the browser, with pretend viewers and a
pretend Streamer.bot: a win, a refund, the countdown, the points list and an open damage round.
**Not tested: real Streamer.bot actions, a real Twitch prediction, betting in real YouTube chat, the timed donate link
in real chat, or a real tip.**

**Next** · Jack makes the four actions, presses Check Streamer.bot, and plays a battle of each kind with predictions on
while live. Then kills, surviving and grind questions.

## Live chat commands handover · 26 December 2026 Taipei

`codex/live-chat-commands` starts at the Live screens commit, `49c125c`. Not merged, nothing deployed. Details:
[Chat commands](08-audience-and-chat-bingo.md#chat-commands-built-26-december-2026).

- **From the game** · `!ship` (or `!tank`), `!tonight`, `!last`, `!grind`, `!challenge` and `!commands`.
- **Links and FAQs** · 13 names ready, all blank. One without a reply is off. Jack can add, remove, and give each
  game its own reply.
- **Answers** · Only on the platform that asked. The same command waits 20 seconds there, and there are at most five
  answers per platform in 20 seconds. Nothing is posted in a dry run.
- **Chat box** · Commands and the bot's own answers no longer show on stream.
- **Dashboard** · New Commands tab, with a box that shows a reply without posting it.

**Tests** · 571 Python tests (28 new) and Ruff passed. A throwaway headless app in the browser: every game command,
saving, a name already taken, removing and switching off. Posting to one platform ran against a fake connection.
Jack tried `!ship` and `!discord` in his real chats on 26 December: "they both work". He didn't list each check.
**Not tested: a real broadcast with viewers using them.**

**Next** · Merge after the Live screens branch, which this builds on. Predictions are the next branch, above.

## Live screens handover · countdown, Starting soon, Be right back, Stream ending · 26 December 2026 Taipei

`codex/live-countdown-screens` starts at T3b, `3b00e8c`. Not merged, nothing deployed. Details:
[Stream layout](12-stream-layout.md#full-screen-scenes).

- **Pages** · `/screen/starting`, `/screen/break` and `/screen/ending`, from Jack's countdown and Twitch scene
  files, with the same artwork and words. Each has its own countdown: 10 minutes, 5 minutes, and off for Stream ending.
- **Dashboard** · New Screens tab: a preview, pause, restart, add or take time, a length or a clock time, the words,
  and "Restart when the scene goes live". The app keeps the clock, so it survives a restart
  (`data/live/screens.json`). Live has to be open for the pages to load.
- **OBS** · Pick a scene for each, then "Add missing sources to OBS". The page goes at the bottom of the scene, and
  the old file sources there are hidden, never deleted. Be right back is the same setting as the Broadcast tab's
  break scene, so picking it also makes tracking count that scene as a break.
- **Fixed** · In OBS the screens were cut off three quarters of the way down: OBS's CSS hides what overflows the
  body. Reproduced and fixed at 2560x1440 with that CSS in the browser.
- **Both games** · Warships and Tanks share the three screens. "Back to Warships" or "Back to Tanks" goes to that
  game's battle or between-battles scene. A screen stays up until Jack switches back:
  battles starting or ending no longer change the scene then (Jack, 26 December).

**Tests** · 543 Python tests and Ruff passed. A throwaway headless app in the browser: all three pages, the
buttons, long titles, zero, and a simulated "scene went live" signal. Adding sources ran against a fake OBS.
Jack ran it in the Windows app with his own OBS on 26 December: "It works in OBS". He didn't list each check.
**Not tested: a real broadcast with these screens.**

**Next** · Merge this branch after T3b, which it builds on.

## Live T3b handover · grind cards · 24 December 2026 Taipei

`codex/live-t3b-grind-cards` starts at T3, `0fa45a5`. Not merged, nothing deployed. Details:
[World of Tanks mode](14-world-of-tanks.md).

- **Cards** · With "My pick", the garage corner takes turns between Current grinds (up to four
  targets) and Last battle. A new result has it for 20 seconds. A spin rule replaces both, and so does
  any spin with "My pick", until that battle is over or the spin is cleared.
- **XP** · Every finished replay adds its total XP after bonuses, never free XP. Also for battles
  played while the app was closed; those stay out of tonight's stats and Last battle.
- **Exact XP** · Added 25 December. The bars also follow the game's own figure from `game.log` when it logs one, so
  results-screen bonuses, research and free XP correct them. Replays fill the gaps. A used bonus also goes on the Last
  battle card. Run in memory on Jack's real log: Škoda T 25 went from 27,011 to 30,536, and the Type 3 Chi-Nu's next tank
  shows as researched. Not yet seen in the running app: a bonus used live.
- **Moving up** · The first battle in the next tank finishes its target and starts the next one.
- **Dashboard** · Live tab → Grinds, only in Tanks. Set, correct, remove and undo targets.
- **Files** · Targets in `data/live/grinds.json`. Wargaming's tank list is fetched again once,
  because the grinds need what each tank leads to.
- **Not included** · Credit targets: Wargaming's balance lags for hours.
- **Bottom bar** · In Tanks the middle box shows two stats side by side: results and survived, damage and
  kills, assistance and blocked (or tanks spotted), best battle and best share. Warships is unchanged.
  Measured in Chrome with real, long and extreme figures: no overlap, nothing cut. Not yet seen in OBS.
- **Sessions** · The History tab is now Sessions: view, continue, delete and restore. Single battles too,
  there and on the Live tab; a deleted battle's number (`n`) is never used again. Deleting a session moves the
  file to `data/live/deleted/`, and never touches replays, grind XP or anything already sent to Studio.
  Checked in the browser on a copy of Jack's sessions.
- **Spin filters** · Tanks only: still grinding, grind targets, never played, no Ace Tanker yet, under 50% wins.
  A tank has to fit all the ones picked, on top of class, tier and nation. New pools for the first four, and
  premium tanks. Checked in the browser with Jack's saved garage list; not yet in the running app or OBS.
- **Faster dashboard start** · The app was ready in half a second; Firefox was holding the page's
  connection back after failed tries while the app was closed. Pages now ask `/live/ping` first
  (`live/web/bus.js`). In a throwaway Firefox, closed for 72 and 92 seconds:
  10 and 20 seconds before, 0.3 after. Not yet tried in Jack's own Firefox.

**Tests** · 519 Python tests and Ruff passed. Throwaway headless app with Wargaming's real tank
list and simulated battles: both cards, the queue, moving up, undo and the Grinds box checked in the
browser, and no Grinds box in Warships. One real battle proved the XP rule in the garage. **Not
tested: a live battle with these cards, the missing-battles check against Jack's account in the
running app, OBS, the full Windows app.**

**Next** · Jack sets his targets and plays: two overlapping battles in different tanks should each
move their own bar, and after three battles the bar should match the garage. T3's own checks (a spun
tank in a live battle, one Warships spin and battle) are still open.

## Live T3 handover · tank spin · 24 December 2026 Taipei

`codex/live-t3-tank-spin` starts at T2, `6b50abb`. Not merged, nothing deployed. Details:
[World of Tanks mode](14-world-of-tanks.md).

- **Spin** · The Tanks tab has the same spin, pools, filters and hotkeys as Warships, with class
  presets (light, medium, heavy, tank destroyers, SPGs). Each game keeps its own spin.
- **Garage** · Exact once Jack signs in on the Tanks tab (his ASIA account). Until then: every tank
  he has battles in, including sold ones.
- **Card** · Large picture from the installed game, battles, win rate, average damage and kills.
- **Battle** · The locked tank is on the battle from the start; a different tank played replaces it.
- **Bottom bar** · The dividers are 3 px: at 1 px the one by the handles vanished in a scaled-down view.
- **Existing Tanks game** · Keeps "My pick" until Jack starts a new game with a spin rule.

**Tests** · 470 Python tests (12 new, 1 skipped) and Ruff passed. Two T2 tests failed after 20:00 on 24 December because they
mixed the real clock with a pretend one; fixed. Throwaway headless app with Jack's public ASIA
stats: 38 tanks loaded, spin, lock, card, pools and dashboard checked in the browser. The
Warships selector loaded his stored port (230 ships) unchanged. **Not tested: the ASIA sign-in and
exact garage list (needs Jack), a spun tank in a live battle, OBS, the full Windows app.**

**Next** · Jack signs in, starts a new Tanks game with "Spin every battle", spins, locks and plays
it. Then one Warships spin and battle. T4 (chaos) after that.

## Live T2 handover · automatic Tanks battles · 24 December 2026 Taipei

`codex/live-t2-tanks-battles` starts at T1, `b65ac7d`. Not merged. Details:
[World of Tanks mode](14-world-of-tanks.md).

- **Battles** · Start and end from `game.log`, or from the growing temporary replay if the log
  can't be read. The tank is named during the battle. Hotkeys and buttons still work.
- **Open game** · Opening Warships or Tanks picks that game and moves OBS off the other game's
  scene. Scenes and the dashboard switch still work afterwards.
- **Results** · Read from the finished replay and saved without a key press. After leaving early
  the result reaches its own battle later, by start time.
- **Shown** · Damage and kills, then assistance, blocked, spotted and base XP. Mastery badge,
  tonight's assistance and blocked, best share of team damage, most played, maps and tank types.
- **Overlay places** · Tanks has its own spots for the battle widget and viewer chat, clear of
  its HUD. Moved in Jack's WoT Stream scene on 24 December.
- **OBS capture** · Each game has its own: "WOWS" in the two Warships scenes, "WoT" in the two
  Tanks ones (fixed in OBS on 24 December; all four had shared one). Not yet seen with Warships open.
- **Settings** · Settings → Tanks battles: on or off, and the game folder (found by itself).
- **Files** · Read-only in the game folder. Tank names come from Wargaming's list, kept in
  `data/live/wot-vehicles.json` and refreshed weekly.
- **Not deployed** · Nothing in this branch, nor T1's `dashboard/studio/research.py` change.

**Tests** · 459 Python tests (31 new) and Ruff passed. The real log and replays put through the
app's own matching: all 41 battles found the right replay, ten of them late. The tank rule
found the right tank in all 46 replays. One real battle left early (M8A1) filled in by itself on
its own row through the running app. World of Tanks was detected while open on Jack's PC. Browser check of the dashboard and overlay parts with
Jack's real battles. **Not tested: a live battle in the full Windows app
with OBS.**

**Next** · Jack restarts the live app from this branch and plays Tanks: one battle to the end, one
left early with another started straight after, and a look at the overlay against the HUD. Then
one normal Warships battle, opening Warships while the app is on Tanks to see it follow. T3 (tank spin) after that. Merging also brings in the Studio work up
to M5, which has its own Windows checks.

## Live T1 handover · Warships / Tanks switch · 24 December 2026 Taipei

`codex/live-t1-game-switch` starts at the M5 handover `d454a37`. Plan and scope:
[World of Tanks mode](14-world-of-tanks.md). Tanks battles are manual until T2.

- **Switch** · Warships / Tanks in the dashboard header, or go to one of that game's OBS
  scenes for two seconds. A change during a battle waits until its result is saved.
- **Sessions** · One per game. Warships keeps `state.json`, Tanks uses `state-wot.json`.
  Older saves count as Warships. The choice is kept in `settings.json`.
- **Scenes** · Settings → OBS scenes has two pickers per game. Tanks borrows the Warships
  scenes until its own are picked, and scenes can't choose the game until then.
- **Off in Tanks** · Chaos (the kill switch still works), ship spin, Warships replays and
  replay statistics. The ship card's space on the between-battles scene is empty until T3.
- **Studio** · Markers from Tanks games are left out of ship research signals. This one-line
  change in `dashboard/studio/research.py` is not deployed.

**Tests** · 428 Python tests (17 new) and Ruff passed. Headless Chrome-engine walkthrough of
the dashboard and overlay parts in both games. The app, scene watcher and scene switcher ran
together against the fake OBS server. **Not tested against real OBS, or with the Windows
overlay, hotkeys and ship selector running.**

**Next** · Jack tests on Windows: pick the four scenes, press Add missing sources to OBS, go
between a WOWS and a WOT scene, switch mid-battle, restart in Tanks, then play one Warships
battle to confirm nothing changed. Jack confirmed the scenes work (24 December); the mid-battle
switch and the Warships battle weren't reported.

## Studio M5 handover · 22 December 2026 Taipei

`codex/studio-m5` starts at M4 handover `1bd18fc`. [Insights](../STUDIO.md#insights)
uses published evidence and 13 measures. Expand after repeat M3 samples and
real M1/M2 streams. No AI calls, scheduler changes or automatic Notion writes.
Preserve the Studio volume including private `insights.sqlite` when redeploying.
Windows acceptance still pending. Test Inbox → Reproduce comparison → Experiment
→ Review → Restore. Check M3 publication after 23 December 03:00 UTC.

**Deployment** · Studio healthy on `9ffde12` at 10:16 UTC. Pipeline stayed on
`4c14df5`, Analytics on `cc6994a`. Rollback files in the VPS sibling directory
`backup-20261222-797dfd7-before-9ffde12`, image tagged
`razorwave-studio:studio-before-9ffde12`. Shared build tag now includes M5.
The five tracked creators still await first publication. Studio recomputes
from the published copy on entry or refresh and every five idle minutes.

**Verification** · 411 Python tests, Ruff, five Node tests, JavaScript syntax
and synthetic Chrome walkthrough passed. Confirmed both deployed findings
from their underlying values through 19 December, each with seven comparable
YouTube stream VODs and limited confidence. No production feedback written.
These are channel uploads. Tracked Live sessions still await the next stream.
Seasonality is flagged for manual review. No seasonal adjustment is applied.

## Studio M4 handover · 22 December 2026 Taipei

`codex/studio-m4` builds on M3 at `4c76b83`. Home now compares equal periods,
shows source and launch priorities, public release counts, projects, streams,
research coverage, opportunities, hypotheses and experiments. See [Studio](../STUDIO.md).
Customise and dismissal preferences stay in the browser. AI briefing awaits M6.

**Deployment** · Studio healthy on `797dfd7` at 09:25 UTC. Scheduler stayed on
`4c14df5`, Analytics on `cc6994a`. Previous files in the VPS sibling directory
`backup-20261222-4c14df5-before-797dfd7`, image tagged
`razorwave-studio:studio-before-797dfd7`. The shared build tag now includes M4.
Verified assets and API responses for all three periods through 19 December,
two experiment reviews, Notion and Journal available, no streams, five tracked
creators awaiting first checks. Retention curves and Reach (CTR) flagged late.
Recheck coverage after collection. No manual refresh or new quota usage.

**Tests** · 394 Python tests, Ruff and five Node tests passed. Isolated Chrome
demo covered all three periods, dismiss and restore, layout persistence, 390px
width, Streams, Journal, Research, Formats, Reach, Catalogue and Status.

**Review** · Jack still needs to try the two-minute Home review
and Research on Windows before merge. M1 and M2 await a real stream. Check M3
after the 23 December 03:00 UTC publication and again after repeat observations.
Next development milestone is M5. Preserve the untracked local tools and notes.

## Studio M3 handover · 22 December 2026 Taipei

`codex/studio-m3` branches from M2 at `556aba2`. M1 and M2 still await Jack's
next stream. No merge until Windows review. Ported the reviewed collector,
ranking and tests from `1585591` into current Studio navigation. Prior dashboard
and separate worktrees remain intact. See [Research notes](../CONTENT-RESEARCH.md).

**Deployment** · Studio and the scheduler run `4c14df5` from 08:57 UTC.
Analytics stayed on `cc6994a`. Daily research is enabled with Pacific-day
limits of 20 search calls and 60 other Data API requests. Studio and pipeline
agree on the five channel IDs, each verified using two sampled public videos.
The operator can change the list in Research. No manual collection was triggered.
Rollback backup `~/backup-20261222-8eaceff-before-4c14df5` and image tags
`razorwave-studio:SERVICE-before-4c14df5`. Restore the Compose overlay too,
set aside the four added research modules and preserve databases and creator settings.

**Evidence** · 393 pytest cases, Ruff, both Node tests and isolated Chrome checks
passed. Tested creator edits, ranked ship evidence and a saved lead. The VPS
served 45 ships and 75 query rows across three windows. Its 16 December sample
contained 1,497 ship/video matches. Marseille led 39 eligible gaps with 10
general uploads, nine creator names, 9,195.5 median views and one guide-style
title. The 90-day ranked channel queries had no match. Relevance sampling,
uneven exposure and title matching limit confidence. Inspect the linked videos.

**Next action** · Verify the first 23 December 03:00 UTC scheduled publication.
Check research status, quota counters, the five creator observations, dated
history and the next 10 due ships. Growth needs more than one observation.
Confirm Jack's Windows review before merge, including the open M1 and M2 checks.

## Studio M2 handover · 22 December 2026 Taipei

`codex/studio-m2` builds on `codex/studio-m1` at `6b99bbc`. M1 remains open for
real OBS, YouTube and Twitch verification. Keep both branches off main until Jack
accepts them on Windows. [Operator notes](../LIVE-ANALYTICS.md#private-markers-and-journal)
cover private markers, optional shortcuts and Studio's Journal.

The simulated 60-second backdate recovered the earlier battle, both offsets,
the saved win and later replay damage. Chrome verified both viewer overlays,
marker capture, saved observations, the stream link and a debrief after reload.
385 pytest cases, Ruff and two Node tests passed. Structured markers use the
existing sync flag, verified present on the Windows PC. Free text is entered
directly in Studio. Preserve the Studio state volume including `journal.sqlite`.

**Deployment** · Studio and pipeline run `8eaceff` as of 05:30 UTC. Analytics
stayed on `cc6994a`. Next collection confirmed for 23 December 03:00 UTC.
Studio and Analytics healthy. Journal API and script served. Isolated VPS
checks saved a debrief and published a duplicated synthetic batch once with
one marker and its linked win. No test entries were added to production.
Rollback backup `~/backup-20261222-658b070-before-8eaceff` and image tags
`razorwave-studio:SERVICE-before-8eaceff`. If reverting, pause sync, preserve
the queue and set aside the new dashboard/studio journal.js and journal.py files.

**Next action** · Start Live from this checkout. Confirm M1 at the next real
stream and M2 with a backdated marker, optional shortcut, recording time,
later battle result and Journal entry. No merge until Windows acceptance.

## Studio M1.1 and M1.2 · 22 December 2026 Taipei

Continuing on `codex/studio-m1`. The Broadcast tab follows OBS and samples
YouTube and Twitch independently. See [settings and Windows checks](../LIVE-ANALYTICS.md).

**Deployment** · Studio and pipeline run `658b070` from 05:05 UTC. Analytics
remains on `cc6994a`. Scheduler next run confirmed for 23 December 03:00 UTC.
The server backup is `~/backup-20261222-8c1e194-before-658b070`, with image
tags `razorwave-studio:SERVICE-before-658b070`. If reverting, pause delivery
and preserve the queue because the old receiver rejects new event types.
Follow OBS and platform sampling are enabled in the ignored Windows settings.
Sync remains enabled. Start a fresh normal Live process to pick up the changes.

**Checks** · 378 pytest cases, Ruff, two Node tests and isolated Chrome tests
passed. Simulated OBS and platform responses exercised automatic start, finish,
zero and nonzero samples. The deployed receiver accepted a synthetic batch twice
in a temporary database and published one six-event session. Hosted Studio was
healthy with zero production streams. No production fixtures or historical uploads.

**Next action** · Jack to test a normal Windows broadcast before merging.
YouTube discovery and Twitch authentication passed with no active streams.
Twitch confirmed the configured account and Live's Get Streams call succeeded.
Verify IDs and viewer samples on both platforms during a broadcast.
Test a recording-only run, a break, reconnect and stop, then wait for the queue
to clear and confirm one finished session. All OBS streams count, including tests.
Disable Follow OBS before untracked streams. Earlier handovers below are historical.

## Studio M1 handover · 22 December 2026 Taipei

On `codex/studio-m1` from accepted `main` at `62a0606`. Live now has explicit
broadcast tracking, a durable queue and a separate preview journal. Studio reads
Streams from the published copy. The scheduler imports SSH batches between runs.
See [operator notes and the Windows test](../LIVE-ANALYTICS.md).
Local tests cover lost receipts, restart, duplicate delivery, failed publication,
privacy, zero versus missing viewers and offline archive staging. No historical upload.

**Deployment** · Studio and pipeline now run `8c1e194`. Analytics remains on
`cc6994a`. Recreated the idle scheduler at 02:48 UTC and verified its next run
at 03:00 UTC. The ignored `data/live/sync.enabled` flag is present on this PC.
Normal Live picks it up at launch. No pending or historical queue was present.
The VPS backup is `~/backup-20261222-cc6994a-before-8c1e194`. Image tags are
`razorwave-studio:SERVICE-before-8c1e194` for studio, pipeline and dashboard.
For rollback, follow [server operations](../DEPLOY.md#existing-studio-server),
preserve pending batches, set aside the two added files `analytics/live_events.py`
and `dashboard/studio/streams.py`, and restore each service's own image.

**Evidence** · 372 pytest cases, Ruff, two Node tests and isolated Chrome checks
passed. Chrome covered preview tracking, break, zero sample and finish, plus
Streams navigation, Formats, Reach, Catalogue retries and Status. The Windows
sender verified a matching SSH receipt against an isolated inbox. On the VPS,
the receiver twice accepted the same synthetic batch in a temporary directory
and published one complete two-event row. Production Streams was empty,
Studio healthy with 73 videos and Notion available, Analytics healthy.

**Next action** · Jack to run the Windows test linked above in normal Live.
Check the queue reaches zero and one finished broadcast appears in hosted Streams
before accepting and merging. Audience samples are manual. M0 verification passed as recorded below.

## Studio M0 handover · 22 December 2026 Taipei

**Windows acceptance** · Jack accepted the deployed `cc6994a` web build on
22 December (Taipei). The release from `codex/studio-m0` follows `7a6c8e4` on
`main`. The [M0 checklist](../STUDIO-ROADMAP.md#m0--production-readiness)
is complete. Continue on `codex/studio-m1` with Windows broadcast acceptance.

**Unattended cycle verified** · Read-only VPS check at 03:30 UTC on 22 December.
The scheduler logged the 03:00 run in advance with no manual refresh request.
The published database recorded daily OK at 03:00:36, search OK at 03:00:45,
bulk OK at 03:00:47 and a Wargaming snapshot at 03:00:47 UTC. Both bulk feeds
covered 20 December. Publication at 03:00:48 matched the file timestamp and
Studio's refresh completion. Cooldown ends at 04:00:48 UTC. The scheduler logged
23 December at 03:00 UTC as next. Studio was healthy and shared build `8c1e194`
with the scheduler. Analytics returned OK on `cc6994a`. No refresh was triggered.

### M0 operations and recovery · 21 December UTC

- The Studio request returned 202, started at 16:32:06 and finished at 16:37:11.
  Daily, search and bulk logged success. The published copy advanced to 16:37:11.
  An immediate repeat returned 409 with cooldown until 17:37:11. Wargaming stayed
  at 12:27:05 as expected for an early run.
- Restored the closed pre-log-time-fix backup to disposable memory with networking
  disabled. SHA256 matched and all 24 base tables scanned. The restored snapshot
  held 87 videos, 1,794 channel days (20 January 2022 to 18 December 2026),
  85,667 video days and 7,189 retention rows. No primary files were replaced.
- The approved Catalogue test changed one long upload from unknown hours to one,
  read it back, cleared the hours and verified the original format and effort.
  In signed-in Chrome, Formats loaded at the root, Reach displayed Long tail and
  Catalogue and Status opened. After deployment, Chrome confirmed the new build,
  coverage warnings, Catalogue counts and the Opportunities notice.
- Windows passed 367 pytest tests, two Node checks, Ruff and
  `uv run --with playwright python -m scripts.studio_browser` with installed Chrome.
  The isolated browser run includes a failed save, retry, persistence and reset.
  On the VPS all eleven renderers and all three Reach measures passed against the
  same published file Studio reads. Notion sync was current. Rollback source is in
  `backups-15bd6da-before-cc6994a` and images are tagged
  `razorwave-studio:studio-before-cc6994a` and `razorwave-studio:dashboard-before-cc6994a`.
  Follow [release and recovery steps](../DEPLOY.md#updating-a-studio-web-release).

### Coverage decisions

- The 53 eligible source long uploads include 14 manually labelled Shorts, all
  three minutes or shorter. These account for 14 of the 17 missing long-upload
  imports. Keep the source types and deliberate format choices. Excluding those
  Shorts and streams leaves **36/39** long uploads with lifetime CTR. The remaining
  gaps are two automatic Idiot's Guides and one automatic crate opening. The 36
  import dates are unknown. A verified lifetime export is needed to refresh them.
  Reporting's daily files cannot supply equivalent lifetime figures.
- Retention still covers 53/53 source long uploads and 16/18 streams after the deep
  refresh. The two uncovered streams have recorded durations of zero and 12,816
  seconds. The reason for absent curves is unresolved. Treat them as unknown.
  Catalogue has 16 manual formats and no production hours for 73 public records.
  Do not infer effort, CTR or audience retention from missing values.
- Status checks individual import ages. Opportunities displays input warnings.
  Video daily comparisons use the recorded UTC publication date. Daily Reporting
  impressions stay on Pacific dates. See [metric definitions](../STUDIO.md#pages).

### Separate work reviewed

- Three research tests passed on an isolated export of `1585591`. The collector
  replaces each ship's sample in a transaction. M3 needs dated history for trends,
  a quota check and a port of the old tab into current navigation.
- Eleven tier and chapter tests passed on an isolated export of `9dd5fc0`.
  Recording clock, Resolve XML and editorial work stay in the separate Windows
  worktree pending OBS and edit-timeline checks. Keep the untracked launchers with
  their respective mic and tier work, ship notes for research, and local audio and
  replay materials out of this release. Nothing was removed.

## Studio handover · 21 December 2026

**Current branch** `codex/studio-m0` from `codex/analytics-reach` at `ad227f0`.
**Production** VPS source and dashboard at `15bd6da`. Only the dashboard was recreated.
Studio still runs the `8cc3a40` build. The scheduler was left running.
Jack's Windows acceptance is pending. No merge or push. The Windows migration is complete.

**Next action** · Continue [Studio M0](../STUDIO-ROADMAP.md) on this branch.
Add browser coverage for signed-in navigation and Catalogue on a disposable copy.
Confirm the next unattended 03:00 UTC run using run history and copy timestamps.
Investigate the gaps below before enabling recommendations. Keep live Catalogue
writes for an intentional edit with Jack. The early refresh and restore drill remain open.

### M0 release inventory

- Local main and the local origin/main reference were at `2fbcc27`. The stacked
  `codex/analytics-foundation` (`4d95837`), `codex/analytics-formats` (`954b7a3`)
  and `codex/analytics-parity` (`32439e9`) tips are already ancestors of
  `codex/analytics-reach`. Review the combined diff once. M0 contains the whole stack.
- `codex/content-research` (`1585591`) is separate. Its scheduler uses
  `RW_RESEARCH=1` and defaults to ten due ships per run. Existing samples only
  prove a previous collection. Check quota and freshness before enabling a schedule.
  Port the collector, tests and ranking to the current navigation in M3. Its old
  `dashboard/app.py` tab layout and `dashboard/search_tab.py` predate the refactor.
- `codex/tier-chapters` (`9dd5fc0`) has a separate worktree and two outstanding
  commits for the tier desk and editorial planning. Other worktrees cover Combined
  overlay, mic presets, playback and strategy. Leave them in place.
  Preserve untracked ship review notes, audio test material, replay spike and
  mic and chapter launchers. None were included in M0.

### M0 operations and data audit

At 16:25 UTC the VPS reported Studio healthy, dashboard responding, pipeline
running, refresh idle, the copy published at 13:15 UTC and Notion current.
Daily collection, search, Reporting and Wargaming showed successful or current
checks. Latest channel, video and playback day was 18 December, Reporting files
19 December, ranked channel searches 13 December and ship samples 16 December.
This snapshot does not establish unattended collection or successful restore.

| Eligible public videos at least a week old | Retention curves | Imported video reach |
| --- | --- | --- |
| Long uploads | 53/53 | 36/53 |
| Streams | 16/18 | 0/18 |

The stored reach import date is unknown. Check the [long-form CTR workflow](../CTR-REFRESH.md)
against the current exported deployment before using any old shortcut. Verify stream
eligibility separately. Daily Reporting files do not establish per-video import coverage.
Of 73 public Catalogue records, none were automatically classified as Other and all
73 lacked production hours. Verify manual labels and capture actual effort before
interpreting efficiency. No live edits were made.

### M0 acceptance and Reach fix

The new report checks reproduced a production exception in Reach → Long tail.
The shared metric mapping had changed from pairs to column names in `8cc3a40`.
`15bd6da` resolves the SQL source separately. Windows passed 366 pytest tests,
Ruff and two Node tests. Run `uv run pytest tests/test_studio_acceptance.py -q`
for the isolated Streamlit and Catalogue HTTP suite. It uses synthetic data,
checks all three Reach metrics, and saves, rejects a stale suggestion and resets a
demo row. Browser navigation remains a separate check.

After the approved one-file deployment, Streamlit health passed and all eleven
report renderers ran against the published VPS copy without exceptions or errors.
Long tail returned its results table for engaged views, views and watch hours.
The previous Reach source and revision are in `backups-8cc3a40-before-15bd6da`
on the VPS. The prior image is tagged `razorwave-studio:before-15bd6da`.

## Studio: full-page analytics and Catalogue · 21 December 2026

Deployed as a source export of `8cc3a40` on `codex/analytics-reach`, unmerged. The Analytics page drops Studio's heading and fills the page
with the Streamlit frame. New **Catalogue** page: every public video with its type, format (Automatic or
set by hand) and production hours, saved per change through `/api/format`; tabs To review, All and Set by
hand. Title-likeness suggestions (`dashboard/studio/formats.py` `suggest`) propose the format of the
closest hand-set title of the same type, with Use and Use all. Checked locally against a copy of the VPS
database.

### Windows and VPS review · 21 December 2026

The first review of `8cfbb46` found a broken default page, a dashboard reading the
primary database, partial launch totals and misleading Catalogue batch results.

The follow-up uses the Streamlit root for Formats, switches the dashboard to the
published copy and requires 28 daily values per launch measure in Formats and
Engagement. Catalogue counts visible suggestions, stops with a saved count on failure
and checks for newer manual formats and hours under the server's write lock.

Windows passed 354 pytest tests, Ruff and both Node checks
(`node --test tests/studio_catalogue.test.cjs`). Streamlit AppTest rendered Formats and
Engagement with synthetic data. Jack's Windows sign-off is still pending.

Deployed `8cc3a40` on 21 December. Recreated only Studio and dashboard. The scheduler
kept running. The previous files and revision are in `backups-8cfbb46-before-8cc3a40`
on the VPS and the previous image is tagged `razorwave-studio:before-8cc3a40`.
Studio passed its health check. The served script selects the root for Formats.
Both web containers read the same published file. Streamlit AppTest rendered three
Formats charts and one Engagement chart on the VPS with real data and no errors.
The signed-in browser flow and live Catalogue writes remain untested.

## Analytics: reach, engagement, ships and early pace · 21 December 2026

Branch `codex/analytics-reach`, stacked on `codex/analytics-parity`; deployed to the VPS on 21 December with the `/analytics/` Caddy route, not merged. New
Streamlit pages: **Reach** (click-through against the share still watching at 0:30, daily impressions
and click-through, impressions after each upload, traffic sources by format and per video, long tail),
**Engagement** (subscribers, likes, comments and shares per 1,000 views in the first 28 days) and
**Ships** (Jack's ship videos against other creators' from the content research). Retention shows
YouTube's relative-retention benchmark. Playback, Monetisation, Reach and Studio Home's Channel pulse
mark uploads and streams. Studio Home has an **Early pace** card comparing uploads under 28 days old
with comparable uploads at the same age. Ships needs the `research_videos` table, written by the
unmerged `codex/content-research` collector; the server copy already has it. Checked locally against a
copy of the VPS database.

## Analytics inside Studio · 21 December 2026

Three stacked branches from main, deployed with `codex/analytics-reach` and still unmerged. `codex/analytics-foundation` moves the
Streamlit pages into `dashboard/insights/` under one `st.navigation` app, themes it like Studio, serves
it at `/analytics/` and shows it in Studio's Analytics frame; it also adds the multi-video retention
comparison (% or time, format median, checkpoints). `codex/analytics-formats` adds format breakdowns
(game, type, length, year), 28-day launch curves, channel-wide playback over time and query trends.
`codex/analytics-parity` adds Peers (peer ratio, production return, 30-second hold), watch hours as a
measure, Studio's format corrections in every page, and removes Studio's own Formats and Timing views.
Checked locally against a copy of the VPS database. The [Caddy route](../DEPLOY.md#analytics-inside-studio) is in place.

## Studio health · 21 December 2026

Branch `codex/studio-health` from main. Adds a read-only `/api/health` route and a Status page with a sidebar
summary. Each source reads Current, Behind, Age unknown, Missing, Failed or Not set up, with thresholds in
`dashboard/studio/health.py`. Checked against the 9 December local database. On the VPS,
expect reach to read Age unknown until the next CTR import, because the stored rows predate `imported_at`.
Status also has Notion **Sync now** and **Refresh YouTube data**. The button writes `data/requests/refresh`;
the scheduler polls each minute, runs the refresh without the Wargaming snapshot and enforces a one-hour
cool-down from its own memory. Deployed to the VPS on 21 December as a source export (`REVISION` names the
commit). `data/requests` is 2770, 1000:10001. Source backup in `backups-20261221-1303-source`. Health, folder
access from both containers and `/api/channel` verified. A real refresh request has not been run yet.

## Studio website · 21 December 2026

Windows migration and Studio review completed. The live VPS runs the scheduler,
Streamlit and Studio. Real analytics and Notion refreshes were verified behind Caddy.
The deployed source changes include font packaging, read-only copy selection and
the Streamlit run caption fix. See [operations](../DEPLOY.md#existing-studio-server)
for the Wargaming credential transfer and verification. Live stays on Windows.

## Playback location · 16 December 2026

Branch `codex/playback-location` extends `codex/analytics-search`. Daily and backfill now
collect playback by Pacific day and video, with a Playback tab, status coverage and
[weekly breakdown](../SEARCH.md#playback-location). Verified the channel refresh, dashboard
and weekly report in a separate local database under `data/playback`. Both Reporting jobs
delivered 30 days through 13 December. The Analytics playback report reaches the same date.
Recheck Latouche-Tréville when 14 December onwards is available. Studio and API periods
must match. Jack requested the PR and merge on 16 December. Windows checks include
the live API refresh and Streamlit smoke test. VPS schedule unverified, no deployment.

## Analytics milestone · 14 December 2026

Separate branch `codex/analytics-search` from main with analytics upkeep from dafb953.
[Plan, capability matrix and usage](../SEARCH.md). Added weekly Analytics collection,
optional Reporting and Studio imports, Search tab, experiment journal and local reports.
Validated Analytics and Studio in an isolated copy. Jack enabled Reporting. Verified
the channel and created the approved daily traffic and combined reach jobs on 14 December.
Both jobs are awaiting first delivery. Search and weekly Markdown now compare matching
channel weeks once seven traffic files arrive. Next, import into the isolated copy and
validate actual CSVs, CTR units and query coverage. VPS alias unavailable. Windows review
and explicit deployment approval still pending. No stream or published content changes.

Update this at the end of every working session: date, milestone, what's done, what's left, decisions made (also copy decisions into `10-open-questions.md`), anything Jack needs to do.

## Audio Lab (15 Dec 2026, codex/audio-lab)

Jack settled on Typing gate with 50% de-essing and 30% RNNoise audio blend.
Speech detection stays enabled at 45%. Reapplying Typing gate preserves these choices.

Typing-only meter test reached about −25 dBFS despite the speech gate. Added Typing gate
with a second OBS gate just before the limiter. To preserve quiet endings and laughter,
it opens at −24 dB and closes at −44 dB with 2 ms attack, 200 ms hold and 180 ms release.
The companion speech gate holds for 120 ms and fades over 180 ms. Check on a fresh take.
Speech gate 30% returns to the single gate.

Installed razorwave-speech.dll alongside the native mic module. The new Speech gate 30%
preset uses Gentle plus RNNoise after the expander and before the final limiter. The dashboard
shows speech probability and offers 30%, 55%, 80% and 100% blends. Gentle removes the gate.
Gate settings are adjustable in Mic/Aux filters. At 30 ms lookahead the gate adds 40 ms,
bringing the custom filters to 72 ms in isolation. Check live sync and quiet starts on
a new recording. Comparison WAVs are under data/audio-lab/native-211554.

The Windows dashboard now monitors OBS Mic/Aux and changes native presets under Settings.
OBS 32.1.1 loaded razorwave-mic.dll from ProgramData and confirmed Gentle on the Scarlett
before the speech gate trial.
The old cable route is retired. Studio can close during a recording. Restore original uses
data/audio-lab/before-native.json. Only switch presets with streaming and recording stopped.
The native filters together delayed a test impulse by 32 ms. Verify total sync, breathing
and quiet word endings on a local OBS recording. See native/mic/README.md for rebuild steps.

Reduced Solo gain passed the new excited test. Leave Windows at 0 dB. The approved
keyboard profile is local in data/audio-lab/studio-keys.npy. To regenerate, run
`uv run python -m audio_studio path/to/Close.wav --start 5 --end 11` with isolated keys
in that interval and rebuild the plug-in. The retired FFmpeg bridge added about 151 ms
in simulation. The native filters use neither FFmpeg nor VB-CABLE.

Scarlett at 0 dB in Windows and full hardware gain reduced high-frequency room noise
relative to close speech. Excited clipped at the interface (red halo, repeated −6 dBFS
plateaux in mono). Added a warning for this pattern.

Offline NVIDIA 70% test (set before Load, confirmed by readback). Compared the bright EQ,
fixed cuts and a dynamic cut on quiet tails with gentle de-essing. The dynamic preview
reduced the measured tails after “heal” and “today” by 6.6 and 5.5 dB after level matching.
Local nvidia70_preview.py recreates the clips. No OBS or dashboard changes.

NVIDIA SDK denoiser improved overall sound but Jack heard swishing. The original test
requested 85% after loading the effect. Post-load intensity changes read back correctly
but sounded effectively full strength. Set intensity before Load on a fresh handle for
each test. Verified distinct 60% and 85% results on local recordings. OBS advertises
nvidia_audiofx_filter but its live intensity behaviour has not been tested.

Jack still heard a muddy, underwater sound on the presence preview. Open-AB.wav compares
that version with fresh EQ from raw takes, using four broad bands of light hiss control
above 2 kHz. EQ-vs-open.wav isolates the effect of that control. No click repair, gate
or live changes. Local experiment saved in open_preview.py alongside the noise takes.

Jack accepts loud clicks. Prioritise voice clarity and low hiss. Clip 1B nearly removed
the hiss but sounded slightly muddy, especially in gameplay. Latest offline comparison
(Clarity-check.wav in the noise take folder) drops click repair and lifts stronger speech
around 2–5 kHz. No change to Live light. Check quieter off-axis speech separately.

Jack heard less underwater processing on the Light + gap previews but still heard hiss
during speech and a prominent click on “activate”. Latest offline trial (clear_preview.py
in the local noise take folder) uses a room spectrum, smooth band attenuation and brief
click repair. Compare Speech-AB and Key-press-AB before considering live changes.
High-frequency energy during vowels is a proxy, not an isolated measurement of hiss.

Jack heard hiss under speech and an artificial, underwater voice in the Combined previews.
Those used raw takes without Live light. Keep Combined out of live use. Revised offline
listening samples use the Light filter with five seconds of Room prepended to learn noise,
then lower the whole signal in speech gaps by up to 12.4 dB. No separate frequency masks
on voice. Check speech quality before considering a live change, particularly since the
offline experiment looks ahead and lets some clicks through.

All eight noise takes completed. Added an offline Combined preview for full sets and
10 ms event measurements on reserved noise samples so pauses do not hide isolated clicks.
Chair gets the lowest weight to preserve speech. No live filter changes. Compare the
original and processed Play, Shift and Voice takes before moving this into the live chain.

Jack liked the keyboard reduction preview, with slight processing during simultaneous
speech. Noise profiles (or launch audio_lab with --noise) captures eight standalone
Scarlett takes in data/audio-lab/noise-*. Keep the first five speech-free. Record Voice
alone, Play with keys and mouse, then Shift with chair movement. Keep gain fixed.
Each noise is tested separately on Voice and its relevant mixed take. The final quarter
of each isolated sample is reserved for evaluation, excluding the last half second.
Mild and Strong previews play original then processed with gain matched on Voice.
Results are raw input experiments, without the Live light or OBS chain. Inspect for
speech damage and intermittent squeaks before considering live use. The final take
builds previews automatically. Build previews can run a partial set (Room, Voice and
at least one noise). New set or switching modes starts a fresh folder.

Standalone Windows tool via `start_audio_lab.bat` (uv supplies sounddevice and numpy).
No admin rights required. Monitor OBS uses a separate read-only localhost connection on
4455 with the existing .env password. Shows Mic/Aux history and selected input peaks.
Silence can be intentional. Meters alone cannot diagnose lost syllables or mute state.

Select the Scarlett and press Record take for each prompt. Keep gain fixed throughout.
Stop discards an incomplete take. New set starts a separate folder. Open results for WAVs
and report.json under ignored data/audio-lab. Repeating a step replaces that take.
The speech comparison uses the 80th percentile of 50 ms RMS levels. Room uses the median.
Movement previews approximate expansion alone at the original input level, without
suppression or compression. The gentle threshold (room + 6 dB) is a listening test only.
Windows input levels may differ from OBS. Calibration itself leaves OBS untouched.

Jack completed all six takes and repeated Excited with lower gain. Repeat room measurements
at the same gain as speech. Compare live mic opens the selected input for peak and level
drop warnings without saving audio. Treat these as prompts to listen.

Hiss and speech offers explicit OBS trials with or without RNNoise. Both replace settings
and order on the four existing Mic/Aux filters. The first backup stays in
data/audio-lab/before-trial.json until Restore original. Trials persist after closing.
Record both starts a normal OBS scene recording (including video) plus a separate raw input
for 24 seconds. Keep OBS idle beforehand and leave its controls alone during capture.
Requires Advanced recording with track 2 as the first recorded audio stream, Mic/Aux
on track 2, FFmpeg on PATH or in ShareX. Silence other sources on that track.
OBS keeps its video even if cancelled. Check recording status if the connection drops.
Open results for the aligned, speech-matched listening comparison and frequency bands.
Noise measurements cover the quiet section only. A muted track or ordinary pauses can
mislead level comparisons. Check word endings by ear before choosing a preset.

Jack's first real RNNoise trial confirmed the preset and paired recording. FFmpeg initially
returned 20.736 s before the MKV finished. Recovered 23.893 s from the same MKV. Now retry
partial decodes and allow Retry last pair from disk without OBS. No remux required.
Live meter warnings and restore still need real OBS testing. No dashboard integration yet.

Jack prefers RNNoise off and liked the offline FFmpeg noise profile. The next live trial
uses Speex at −9 dB with the same gentle dynamics. The 24 s prompts now separate typing
alone (15–18 s) from speech with typing (18–21 s). Only new pairs report the isolated
typing peak. Listen-raw-then-light.wav uses the quiet opening as an offline noise sample,
separate from the live OBS filters. Leave Air and phantom power off for this comparison.

Speex −9 dB tested with Jack. Speech continued into the first second of the typing prompt,
so the typing peak now uses 16–17.5 s. Check the clip before interpreting peak changes.

Jack prefers the offline light preview. Experimental Live light in Hiss and speech sends
the first Scarlett channel through the same FFmpeg filter to the installed 48 kHz VB-CABLE.
Only use with the cable free. Other apps listening to it can hear the mic. Start light
and stay quiet for four seconds. Switch OBS saves Mic/Aux routing in data/audio-lab/light-route.json,
selects CABLE Output, bypasses OBS suppression and keeps the remaining dynamics.
Record both before going live. Stop and restore with OBS idle returns the previous mic and
suppression state. If interrupted, reopen the same collection and use Stop and restore.
The pipe and simulated devices passed a short playback check. Verify actual latency, level,
long-run stability and restoration on Jack's setup before stream use.

Fixed Windows Live light startup error −9999. Reproduced with silent output alone on the
worker thread. Initialising COM on that thread allowed six seconds of synthetic silence
through the real VB-CABLE with zero interruptions. Device errors now name the local
endpoint. Restart Audio Lab before retrying. Mic capture and OBS routing remain to test.

## Handover (15 Dec 2026)
The Santa template and existing default board now use **2026 Santa Crate Ship Tier List**. The queue remains grouped by rarity.

Recording cards now include ship artwork beside the name, tier and class in the Rankings rows. Direct Chrome window capture works from `/record` with cursor capture enabled.

Tier list recording update. Set up at `/`, click **Record** to rank in Chrome at `/record`, and capture `/obs` in OBS. Both recording pages show the tier buttons and queue. The source mirrors the presenter’s pointer and button highlights. The desk stays private.

**Tier lists** on `codex/tier-list`. Run `start_tierlist.bat` and use `http://127.0.0.1:8770/obs` as a 1920×1080 browser source. The separate desk has the 150 Santa drops, maps, tech trees, custom entries, optional Streamer.bot votes, undo, autosave, edit logs and PNG export. See [tier list guide](../../tierlist/README.md). Combined colours and font are fixed for this tool.

Chrome practice check covered all 150 images, a full PNG download and a 125-ship tier split across seven close-ups. Confirm OBS capture and real chat with Jack on Windows before merging. No changes to existing scenes or the live app.

Ship cards now use the large Wargaming image, falling back to medium then small when a URL is missing. Existing cached image URLs work without a resync.

**Combined overlay and viewer chat** on `codex/combined-stream-overlay` from main. Jack's local look is Combined, Montserrat and Charcoal. Preview retains the older styles. The port keeps its OBS layout, with a light selection card, dark supporting panels and no permanent reveal over the game. The compact battle widget uses the same font with an orange accent.

Viewer chat is OBS only. Open OBS before starting the live app. With scene switching enabled the app adds **Overlay: battle chat** to the configured battle scene if it already has the local widget. Otherwise use Settings → Add missing sources to OBS. The full-screen /overlay also includes chat. The viewer chat box is 467×450 at (8,604), aligned with the team list. Older 720 px sources show the narrower column too. Messages wrap, scroll when oversized and fade away after 30 seconds. Port chat is unchanged. The source can be hidden in OBS. Preview → Show sample viewer chat uses fake messages. No player-side overlay or input changes.

Jack approved the overlay for merge on 15 Dec. The three implementation commits are `b538f7e`, `b98c357` and `a799edb`. Both scenes were checked in Chrome using game screenshots and simulated chat. The automated checks covered OBS source setup with a test server. Live Streamer.bot delivery in OBS remains unconfirmed. Named stream presets and the panel editor are next.

## Previous handover (14 Dec 2026)
**Overlay readability milestone complete** (`codex/overlay-readability`, implementation through `33f91ff`). Jack tried the port overlay on Windows and confirmed the scene switch fix in OBS. He approved the widget design. A live match check of the new controls and map names is still useful.

**In-game widget controls.** Live → In-game widget previews the current battle or a labelled example. Choose which heading and ship fields appear, choose the bottom section and apply to stream. Automatic uses the active topic in Free Play. Other choices are topic, objective (locked selector challenge), selection method, results, custom text or hidden. Missing text collapses the row. Settings persist globally for now. No change to OBS sources. Tested in Chrome with synthetic data and 880 layout cases, 230 pytest tests passed and Ruff clean.

Jack streamed on Sunday 13 Dec. The port layout worked well as a prototype. Tracking worked, with manual result entry when leaving early. Co-op filtering remains unconfirmed. Keep the manual option.

**Map names.** Replay headers use the installed English map catalogue for both battle tracking and replay statistics. The reader looks beside the replays folder, caches the catalogue until restart and falls back to formatted identifiers. Existing saved battle records are unchanged. All 23 distinct maps in the local sample matched.

The port bar fits its three columns independently. Long topics wrap over as many lines as needed within the existing box. The battle header drops the counter first, then tightens spacing and prioritises the map. Long ship names scale separately. Preview → Between battles → Try a stream topic is local to Preview. It warns below 30 px at the default source size. The dashboard still sets the live topic.

Checks passed on 14 Dec: 228 pytest tests, Ruff and 320 synthetic Chrome layout checks across the four bundled fonts, both looks, two HUD styles, long topics, rotating content and long map and ship names. Still to check in OBS: try a long topic through a stats rotation and compare the next battle's map with the loading screen.

**Next** is [in-app customisation and named presets](13-overlay-panels.md#stream-test-follow-up), keeping the layout. Later, try letting chat vote on a shortlist of ships. M2 still awaits the paper test (Q6).

**Follow-up, 14 Dec.** Custom topics now stand alone throughout the session. The chaos source starts hidden until the first state. Jack confirmed the scene switch flicker is fixed in OBS. The in-game widget now omits the Free Play heading throughout the session, including before a battle and at the final score.

## Previous handover (11 Dec 2026)
**Where things are.** M1 is tested on Jack's Windows PC and merged into `main` (`41cbdea`). M1b steps 1 and 2 are tested on Jack's PC (4 random battles, 11 Dec) and merged into `main` (`8239c18`). Step 2c (potential, assists, captures), the battle widget redesign, the bottom bar in three boxes and the side panel cards from replays are merged into `main` (`4078200`, 11 Dec). Leaving early and co-op still to try on a stream. Next: Jack's styling pass (colours, fonts), mode tie-in and customisable text.

**M1b step 1 built** (`11-replays.md` → Step 1): `live/replays/` watches the newest version folder of the replays folder (found automatically: `D:\Games\World_of_Warships\replays` on Jack's PC) once a second, read-only. `tempArenaInfo.json` appearing starts the battle with the ship you're in; the finished `.wowsreplay` (or the arena file gone for 10 s) ends it and opens the result form. Map, battle type and replay file go on the battle; the map shows in the dashboard's battles table. Hotkeys still work; whichever is first wins. Settings → Replays: on/off, folder, which battle types count (Random and Ranked by default). Locked ship ≠ the ship you're in → a dashboard notice. `python -m live replay FILE` shows what's read. Checked on Jack's real folder: auto-detect works, old replays are ignored, his newest replay reads as Smolensk on Faroe.

Step 1 tested by Jack with one random battle (11 Dec): started and ended by itself, OBS switched, ship and map right.

**M1b step 2 built** (`11-replays.md` → Step 2): after each battle the finished replay is read in a separate process, and the result form fills in win/loss/draw and survived with a line of damage · kills · spotting, for Jack to check and save. The battles table gets a "From replay" column. Needs `wows-defs/res` (present on Jack's PC) or Settings → Replays → Game definitions. Checked on Jack's real replays: Encounter (11 Dec) reads as loss, sunk, 139,538 damage, 3 kills, 12,241 spotting.

Jack confirmed the Encounter numbers are right (11 Dec).

**Tested by Jack, 11 Dec 2026 (night of the 10th):** 4 random battles with no F1/F2 (Belfast, Groningen, Prins van Oranje, Jutland). Every one started and ended by itself, OBS switched both ways, the right ship and map each time, and the form was filled in for 3 of 4 with the right result. Groningen failed: the replay was read a second before the game finished writing it (fixed: wait until the file settles, retry; plus "Read again" on the battles table). Still untested: leaving a battle early, a co-op battle.

**M1b step 2c built** (branch `live-m1b-2c`): the replay reader also gives potential damage (damage-stat category 3), assists ("Assisted in destruction", ribbon 54) and captures (ribbons 10 + 11, one number), from the Avatar's `privateVehicleState.ribbons` via nested property updates. Ribbon 5 (destroyed) equals the kills in all six of Jack's replays, which checks the decoder; 54 as the assist ribbon is still to confirm against a results screen. Tonight's numbers view: damage and kills, then spotting and potential, then assists and caps (only when there are some).

**Jack confirmed** potential, assists and caps against the game's results screens (11 Dec). **Bottom bar's middle box takes turns** every 9 s: the results boxes, damage and kills tonight, best battle (damage and ship), survived N of M; each only when there is data. The bar picks one layout (both handles, one at a time, or none with smaller text down to 70%) that fits every middle page, so a page change never moves the other boxes (Jack saw it jump, 11 Dec). **Bottom bar in three boxes, the middle one wider** (Jack, 11 Dec): mode on the left, tonight's stats taking turns in the middle, one handle at a time on the right (YouTube, then Twitch). Only the box that changes is swapped, so a turn never redraws or jolts the whole bar. The next ship left the bar: the ship card shows it. One text size fits every middle page and both handles. **Side panel cards from the replays folder** (header only, rescanned every 30 s): most played this week, this month, this year and all time; maps this month; ship types this month. A card is left out if it has under 3 battles or repeats the one before.

**Battle widget redone** (same branch): in a battle it shows the battle number, type and map, then the ship large, then tier, class and nation, then tonight's last 8 results as small boxes and the score. No drop shadow. Fits the 430x150 source; checked with a long name and nine results, and with the first battle of the night. Between battles it is unchanged.

**After each game patch:** re-extract the game definitions into `wows-defs/res/` (git-ignored), or results stop being read (the form still works).

**Other stream layout work** in `12-stream-layout.md` includes chat and alerts from Streamer.bot, chaos HUD and overlay hotkeys.

**Files Claude Code needs that are not in git** (on purpose): `.env` (OBS password, API keys), `data/` (settings, saved games, screenshots: `data/live/preview/` is empty on Windows, so Preview shows a grid until Jack adds `battle_*.png` / `port_*.png` at 2560×1440; they show other players' names, never commit them), `wows-defs/`.

**Still open:** Q29 (chaos HUD), Q6–Q17 for later milestones.

**Known loose ends:** the in-battle ship banner still uses the old synthwave look on stream; the chaos HUD and banner are full-canvas sources; overlay hotkeys not built (the hide-cam one needs a camera source setting again); chat shows once Streamer.bot sends messages (untested with real chat); no alerts yet; the bingo board spot is empty until M2.

## 11 Dec 2026: console freeze, OBS refresh, spin landing, bar once locked (Claude Code, on `live-m1-shell`)
- **Start/End battle stopped working (10 Dec, 23:2x):** the admin console was in select mode (a click in it), so the app's next `print` blocked the main loop and every command answered "The app is busy". Battle 1 that night (Harbin) was never saved. Fix: `live/console.py`: Quick Edit off and all console output through a background writer that never waits (lines are dropped, and counted, if the window stays paused). Test: `tests/test_console.py`.
- **OBS sources didn't reload on restart:** the pages' own reload on a new boot id works in a normal browser, but OBS's didn't. The app now asks OBS to refresh every browser source that points at this app (localhost/127.0.0.1, our port) at startup, through the WebSocket (`ObsSwitcher.refresh_pages`). Quiet when OBS is closed. Tests in `tests/test_obs.py`.
- **Spin landing:** a strip of names scrolls behind a centre line and slows to the winner; the winner pops in the accent colour, underlined, the heading changes to "Next ship", held ~2 s, then the full card.
- **Bottom bar spare room:** Jack's handles with the YouTube and Twitch logos (@RazorwaveTV for both, editable on the dashboard under "On stream between battles"). When only one fits they take turns every 8 s. Career totals are gone from the bar (still in the side panel's Most played page). Jack turned down "Picked from" / "Spins tonight".
- Tonight panel: rows fill the panel (with 2 battles they used to stop at 80 px and leave a gap that looked cropped), tier and class under the ship name, and a second page of damage · kills · spotting that it turns to every 7 s once replays fill `battle.replay` (M1b).
- Tested on Windows by Jack and merged into `main` (11 Dec).

## 10 Dec 2026: spin in the card, chaos starts killed, bottom bar fits (Claude Code, on `live-m1-shell`)
- Jack's test: kill switch hides chaos on stream (works); spin and lock work, but the spin never showed on stream, the card went blank while spinning, and the bottom bar squashed the career numbers ("3,…").
- Chaos now starts **killed** (off, overlay hidden) until Start (Jack: "it should also be killed by default").
- The spin plays **inside the ship card** in the flat style: "Spinning · pool", the names slow down and stop on the winner, then the card shows the ship. The old full-page spin source (`/el/spin`) is retired; "Add missing sources to OBS" hides "Overlay: ship spin" (Jack can delete it).
- Bottom bar: the career numbers only fill spare room; any that don't fit whole are left off.
- Checked at real source sizes against Jack's live data (fake spin fed to my browser only). 181 tests, ruff clean.

## 10 Dec 2026: M1 test on Windows, sources per part, dashboard rebuilt (Claude Code, on `live-m1-shell`)
- **Jack's test:** launch, OBS switching, F1/F2/F3, result form, table edits and restart all work. In OBS, "WOWS Stream" had only the Intermission source, so the in-battle scene showed the port overlay: with Jack's OK, an "Overlay" (`/overlay`) source was added there over the OBS WebSocket and Intermission removed from that scene.
- **Tonight panel** for the camera's corner while Jack has no camera (his pick).
- **One OBS browser source per overlay part** (Jack's idea): `/el/<name>` pages (`live/web/element.html`, `elements.js`, `elements.css`); `/overlay` and `/intermission` now compose them (`scene.html`). `live/layout.py` is the source list. Dashboard → Settings → Overlay sources: "Add missing sources to OBS" (`live/obs.py` `add_sources`) and the addresses. The layout editor, `settings.layout`, the camera/game source fields and OBS moving are gone; older settings files load and drop those keys.
- **Feed over WebSocket** (`live/feed.py`, `bus.js`), so many sources don't hit the browser's 6-connection limit.
- **Dashboard rebuilt** (`dashboard.html`, `dash.css`), Jack's pick "Live screen + setup": a Live tab with one Start/End battle button, the result form inline, the ship row, the battles table, Tonight and what shows between battles; New game, History and Settings separate. Chaos and Ships tabs keep their pages with the same quiet look laid over them (`live/web/embed.css`, added by `live/server.py` to the two control pages only).
- Fixed: the new startup line had an arrow the Windows console can't print, which stopped the app starting; the console now replaces characters it can't show.
- Later the same evening: "Add missing sources to OBS" put every source into both of Jack's scenes (its "Failed to fetch" was a dashboard tab left from before the restart). The game frame had slipped to 0, 0 in OBS and was put back at 19, 19. **Tonight moved level with the bottom bar** (x 1816, y 1128, 720×288, Jack's pick) and now fills its source's height.
- **Kill switch turns chaos off** (Jack): Ctrl+Alt+F12 clears everything and sets a new `killed` state. Nothing rolls, Pause does nothing and the chaos overlay hides until Start. Before, a kill only cleared the effects and the timer carried on.
- Jack's second round (port scene screenshots): offset shadows removed from every overlay part (flat.css `--shadow: none`); Tonight fills its source exactly (rows that don't fit are dropped, no cut-off); the ship card is now our own flat element (`/el/card`, name, tier, class, nation, picture, battles, win rate, avg damage, last played), shown from the spin landing until F1; new chat element `/el/chat` fed by Streamer.bot (latest 40 lines, kept in memory only, hidden with zero chatters).
- Pages reload themselves when the app restarts (the feed sends a boot id first), so OBS sources pick up new page code without a manual refresh. Found because the kill switch fix didn't show: OBS was still running the old chaos page.
- Tests 177, ruff clean. Checked in the browser on a scratch copy (port 8790): Live (between battles, result form, saving a result), History, Settings, Chaos; the Ships tab needs the real database, so only Jack's app shows it.
- Jack's third round ("something in those gaps at all times"): **the port scene is never empty.** Every part has a fallback of real facts: the ship card shows the ship pool by class before a spin, the side panel rotates How tonight works / Spins tonight / Most played / Ship pool while chat is quiet, the corner shows Last stream (or Career) before the first battle, and the bottom bar shows career totals. Details and the order in `12-stream-layout.md` ("Never empty"). Ship card stats shrink one by one so "Feb 2025" no longer cuts off. Checked at real source sizes on a scratch copy in four states (fresh stream with a past game, ship spun, mid-stream with chat, first stream with no history). Tests 181, ruff clean.
- On Jack's stream: the side panel was blank because "WOWS Stream Port" had no "Overlay: chat" source (Add missing sources had run before chat existed); added with the app's own Add missing sources. Tonight had slipped to 1840, 1104 and was put back at 1816, 1128. The corner's heading no longer wraps ("Last stream · Today", the line shortens with …) and lines that don't fit are dropped; the bottom bar keeps the stats beside Jack's own text.

## 10 Dec 2026: Jack's picks: flat + Fredoka, right-hand bar, bottom bar text (Claude Code, on `live-m1-shell`)
- Look: Jack prefers the **flat card** with **Fredoka + Nunito**; that's now the default (headings in normal case; only Anton is in capitals). Soft is still an option.
- Framed port rearranged: game top left, a bar down the right with the ship card (bingo board while Bingo runs) above chat at half the bar, a bigger cam (720×405) bottom right overlapping the game's corner, the bottom bar beside it. Bingo board has a box in the editor now; it fills in with M2.
- Bottom bar: **Current activity** or **My own text** (up to 60 characters), set on the dashboard's Game tab. "Battle n of N" only appears when the game has a battle limit.
- Later for the bottom bar: Gauntlet challenge (M3), chat bingo link (M5).
- Fredoka and Nunito are bundled in `streamui/web/fonts/` (variable fonts from Google's fonts repository on GitHub, OFL, licence texts alongside); the stream loads nothing from Google with the default look.
- **Jack:** in OBS, keep the camera source above the game capture in the between-battles scene (they overlap at the corner).
- Tests 181, ruff clean, checked in the browser.

## 10 Dec 2026: softer look and font trial (Claude Code, on `live-m1-shell`)
- New `settings.look` (style, font, framed-port background), picked in Preview under **Look**. Default is the new **soft** style: no hard shadows or thick borders, rounded white cards, normal-case headings, bigger chat text. The old flat card is still there as an option.
- Font trial in Preview: Inter, the old Anton, and six from Google Fonts (Nunito, Lexend, Atkinson Hyperlegible, Fredoka + Nunito, Rubik, Outfit). **Jack:** pick one; then it gets bundled so the stream doesn't need Google.
- Framed port default reworked: chat down the whole left column, cam under it, a taller topic strip beside the cam; the ship card is off by default.
- Chat only shows whole messages (drops the oldest that don't fit). Topic strip text scales with its height.
- Not yet following the look: selector card/spin and the in-battle ship banner (still synthwave).
- Tests 180, ruff clean. Checked in the browser on both screenshots.

## 10 Dec 2026: layout editor (Claude Code, on `live-m1-shell`)
- **Layout editor in `/preview`** ("Edit layout"): every box on both screens can be picked, dragged, resized (8 handles, Shift keeps shape), snapped (screen edges/middle and other boxes; Alt off), nudged with the arrow keys, typed in exactly, or switched off. "Use on stream" saves; "Undo changes" / "Defaults". Details in `12-stream-layout.md` ("Layout editor")
- New `live/layout.py`: one layout per screen (`battle`, `between`), checked and merged with defaults; old settings (widget and the two panel spots) move over only if Jack had dragged them. `live/web/layout.js` / `layout.css` place everything; `drag.js` removed
- **Framed port is the between-battles default**: game hole at x 616, y 24, 1920×1080, ship card and chat in the left column, cam bottom left, topic strip under the game (battle n of N, mode, next ship, W/L boxes). In battle: the locked layout (widget, cam frame, chat space, alerts)
- On stream the camera frame shows; chat and alerts stay empty until those steps land. Preview shows samples
- **OBS:** "Save and move OBS camera/game" places the camera (and between battles the game capture) in the matching scene to the boxes, scaled to the OBS canvas. Source names go in dashboard → Settings → OBS scenes. Tested against the fake OBS; **unverified against real OBS until Windows**
- Tests: 179 pass, ruff clean. Checked in the browser: drag, resize, undo, save, framed port with both screenshots, real pages show no samples
- **Jack to do (Windows):** in OBS, name the camera and game capture sources on the dashboard, set the between-battles scene, then lay out both screens in Preview and press "Save and move OBS camera/game"
- Not done yet: boxes for the chaos HUD (Q29) and the ship banner; the overlay hotkeys (hide cam, cam to corner, hide overlay)

## 10 Dec 2026: answers and layout mockups (Claude Code)
- Answered: Q19–23 (replays: automatic start/end with a setting; random and ranked; form shows result, damage, kills, spotting; nothing from replays on stream; achievements skipped), Q25/Q26 (Jack has no chat or alerts on stream and wants both: ours, from Streamer.bot), Q28 (Jack makes Starting soon / Break / Ending scenes himself)
- Layout concepts in `docs/build/mockups/stream-layouts.html`: B1–B5 in battle, P1–P4 between battles (facecam, chat, alerts)
- **In-battle layout locked (Jack):** cam 720×450 over team chat (hotkey hides it ~10 s); chat in the damage panels' old spot (Jack moves the panels top right in game); no cam → chat in the cam's slot; alerts below the battle timers. Numbers in `12-stream-layout.md` ("In-battle layout"); mockup cut to these three states. **Jack to do:** move the damage panels in game. Next: between battles
- **Between battles drafted** on Jack's port screenshot (`data/live/preview/port_vampire.png`, not committed): after Jack's feedback (P1's cam smaller, P2's chat spot, keep it uncluttered): P1 cam on (800×450 at x 8, y 122 with the battle list under it; info panel and chat in the gap by the ship stats panel), P2 cam off (panels left), P3 ship selector only. Chat sits in the same spot in all three. Stats panel (x 2145+, height changes) and carousel kept clear. **Jack to confirm**
- **Between battles, round 3:** P1 quieter (battle list folded into the info panel, chat fades after ~1 min). New P2 'framed port': game capture scaled to 1920×1080 in the between-battles OBS scene, chat column left, cam bottom left, topic strip bottom; nothing covers the game. Overlay hotkeys planned for both scenes: hide cam, cam to corner, hide overlay (`12-stream-layout.md` step 2). **Jack picked P2 (framed port)**; he wants to arrange it himself (drag/resize in Preview, e.g. chat half height with the ship selector above it, bingo board on top)
- Battle HUD re-measured on Jack's 1440p Latouche-Tréville screenshot (saved as `data/live/preview/battle_latouche.png`, git-ignored: it shows other players' names). Bottom left is not free (own ship, speed, damage panels); the only clear space is the left gap between our team list and team chat (about 530×270). `/preview` zones updated to match. Kill feed and team chat lines weren't in that shot. Still need a port screenshot for P1–P4
- The mockup only shows the screenshot when served over http (it uses relative paths): `uv run python -m http.server 8790` in the repo folder, then `/docs/build/mockups/stream-layouts.html`

## 10 Dec 2026: replay spike done (planning chat; recorded by Claude Code)
- Findings in `11-replays.md` (client 15.11, five randoms). Live reading works: `temp.wowsreplay` can be polled during a battle (within about 2 s); damage, kills and spotting match the results within 1 point. The post-battle results (ribbons, citadels, XP, winner) are only in the finished replay, and only if Jack stays to the end
- Q18 and Q33 answered (folder is `replays/<version>/`). Plan updated: step 2 now moves the spike scripts into `live/replays/`; new step 2b is a live battle feed for bingo suggestions (suggested, never ticked by itself)
- `wows-defs/` added to `.gitignore` (Wargaming's extracted files; the repo is public)
- **Jack to do:** get the spike scripts into the repo folder (they're only in the cloud workspace); delete `replays/_live_test*` (about 270 MB) from the game folder when done with them

## 9 Dec 2026: ship rule, shared between-battles screen, stream layout planned (Claude Code, on `live-m1-shell`)
- Flat card is the default widget style (Jack's choice). Between-battles text made much bigger (nothing under 30px at 2560) and ships split over lines
- Between battles: the "no rules, just playing" line is gone. The info panel is shared by every mode; the second panel is chosen by the mode (battles now, the Bingo board in M2)
- **Ship rule at New game** (any mode): My pick / Spin every battle (lock clears at End battle) / Spin once, keep the ship, plus a ship pool (selector preset, applied only at game start). My pick ignores the selector and adds a Ship field to the result form; ships can also be typed or corrected in the battles table. If the selector isn't running or the pool is missing, the game still starts, with a notice
- Tests: 28 in `tests/test_live.py` (a fake selector stands in for the real one). **The real selector path (preset and clear) is unverified until Windows**
- Stream layout planned in `12-stream-layout.md` (facecam frame, chat, alerts, chaos HUD slots, scenes); questions 24–29 for Jack
- Jack's overlay principle recorded as rule 2b in `00-context.md` (supplementary, facts only, no commentary or placeholder text). Applied to the between-battles screen and the widget; the stream layout plan follows it. Q30 (existing joke lines) and Q31 (full screen vs panels over the port) added
- Q30 and Q31 answered: ship-card joke lines removed (chaos cover lines kept). **Between battles is now two flat panels over the port** on a transparent page: info (game, battle count, next ship, score) and the mode's panel (latest ten battles in free play; nothing is drawn for battles not played yet). Positions are saved settings (`layout.intermission.info` / `.panel`) and dragged in `/preview` ("Move widget and panels", then "Use this spot on stream"); older settings files get the defaults. The default spots are guesses in the side margins: no port screenshot here yet. Tests: 157 pass, ruff clean. The ship card change is unverified until Windows (no selector data on the Mac)
- **OBS scene switching (Q32 answered):** `live/obs.py` talks to OBS's WebSocket (v5). Start battle → in-battle scene; End battle / Cancel → between-battles scene. Dashboard Settings → OBS scenes: on/off (off by default), Check OBS (lists scenes), two scene pickers, Switch now, host/port. Password only in `.env` (`OBS_WEBSOCKET_PASSWORD`, now loaded for headless too). A failed switch is one dashboard notice and never stops the game. Tested against a fake OBS server (auth, wrong password, unknown scene, OBS not running); **unverified against real OBS until Windows**
- **Between battles option:** Panels / Ship selector only / Nothing (Game tab; saved in the game, carries over to the next one). Tests: 166 pass, ruff clean
- **Jack to do (OBS):** Tools → WebSocket Server Settings → Enable; put the password in `.env`; make an in-battle and a between-battles scene; Settings → OBS scenes → Check OBS, pick both, switch on
- **Jack to do:** on Windows, start a game with Spin every battle and a pool, and check that the pool is set and the lock clears at each End battle; answer 24–29. **OBS: the between-battles scene now needs the game capture under `/intermission`** (it no longer covers the screen). Put a `port_*.png` in `data/live/preview/` and drag the two panels clear of the port's menus

## 9 Dec 2026: replays planned (Claude Code)
- Jack asked for the app to read the WoWS replays folder (win/loss, damage, stats, achievements) and confirmed reading replays is allowed (read-only; recorded in `10-open-questions.md` and noted in `00-context.md`)
- Plan in `11-replays.md`, new milestone **M1b** (`live-m1b-replays`) after M1 merges and before M2. Questions 18–23 added
- **Jack to do:** switch replay recording on if it isn't, and copy a few replays (win, loss, sunk, co-op or ranked) into `data/live/replays/` for the spike (step 0)
- No code yet

## 9 Dec 2026: M1 shell built (Claude Code, branch `live-m1-shell`, not committed yet)
- New package `live/` (one app on port 8765): `python -m live run` (Windows, admin) or `start_live.bat`; `python -m live run --headless` for pages only; `python -m live check` checks the content files
  - Dashboard at `/`: start/end battle, result form (opens itself after End battle), battle table with editable results and notes, mark a moment, new game / end game (old game goes to History), chaos state + kill switch; the chaos and selector control pages are embedded as tabs (`/control` and `/selector` redirect there)
  - `/overlay` (2560×1440 browser source): chaos HUD + ship banner + the mode widget (top-left by default, movable). `/intermission`: flat between-battles panels over the port (since 9 Dec: info panel + battles list, W/L/D and next ship; spin and ship card included). `/masks` unchanged
  - `/preview`: the overlay and intermission over a screenshot (or a grid) with fake data: five scenarios, "play 10 battles", synthwave/flat toggle, 1440p/1080p, rough HUD zones, drag the widget and save its spot. Never touches the real game, chaos or files
  - One multiplexed `/feed` per page (iframes share their parent's), so OBS's browser sources stay inside the 6-connection limit
  - Game state saved to `data/live/state.json` after every change (atomic); after a restart the game comes back but chaos always starts in READY; a corrupt file is moved aside with a notice. Finished games in `data/live/history/`
  - Hotkeys added to the chaos map: Ctrl+Alt+F1 start battle, F2 end battle, F3 mark, F5 ship spin, F6 lock ship; F12 kill still clears instantly in the hook
  - Selector runs in its own thread; if it can't start (no account, no database) the dashboard says so and everything else carries on
  - Free play is the only mode so far (Bingo, Gauntlet, Chat vs Me are M2+)
- Content: 39 objectives (target 50–75 before bingo goes live; every pool already fills a 25-square card), 25 handicap cards; widget default moved to top-left (Q3 updated) because the kill feed uses the right-hand strip
- Additive changes only to existing tools: `SelectorApp` takes an optional hub/log/quiet; `streamui` serves `/flat.css` and Inter. `start_chaos.bat`, `start_selector.bat`, `python -m chaos`, `python -m selector` unchanged
- Tests: `tests/test_live.py` (23 tests); `uv run pytest` 150 passed, ruff clean. Pages checked in a browser at 2560×1440 and 1920×1080; Inter and Anton load
- **Jack to do:** test on Windows with `start_live.bat --dry-run` first; repoint OBS: in-battle source → `http://localhost:8765/overlay` (2560×1440; it includes the ship banner, so remove the separate banner source), between-battles → `/intermission`, Game Capture covers stay `/masks`; drop full-res screenshots (`battle_*.png`, `port_*.png`) in `data/live/preview/`; pick synthwave or flat in preview
- Found in preview: the chaos status strip (existing chaos overlay, unchanged) sits over the team chat area (left, y ≈ 950–1020). Not moved yet; Jack to decide
- Next: Jack's Windows test, then merge M1; then M2 (Bingo)

## 9 Dec 2026: M0 (Claude Code)
- Read the pack and the code; baseline `uv run pytest` 127 passed, ruff clean
- Went through the M1/M2 open questions with Jack; answers in `10-open-questions.md` (name `live`; `/` = dashboard, Jack repoints OBS to `/overlay` and the selector sources to 8765; Ctrl+Alt+F1/F2/F3; HUD style and tick style decided in preview; widgets movable; ship pool = preset at setup)
- Pending from Jack: full-res 1440p battle + port screenshots in `data/live/preview/`; paper test results (before M2)
- Next: M1 plan presented to Jack; waiting for his go-ahead before writing code (branch `live-m1-shell`)

## 8 Dec 2026: pack written (planning chat)
- Plan only; no code for this build yet
- Repo `main` at 926b34d: chaos engine and ship selector merged and in use on stream; analytics VPS work on branch `brief-06-analytics-upkeep` (PR #1, unmerged)
- Jack is playing paper bingo tests with the cards in `reference/`
- Next: M0 (agree open questions with Jack), then M1
