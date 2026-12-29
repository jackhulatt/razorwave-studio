# 12: Stream layout (chat, alerts, facecam, scenes)

**15 Dec 2026 update.** The Combined look is the default. Before the camera arrives, `/el/battle-chat` uses a 467×450 box at (8,604) aligned to the team list in OBS. It shows up to six recent YouTube and Twitch messages, newest at the bottom. Messages wrap, scroll if taller than the slot and fade out over the last two seconds of a two-minute lifetime (30 seconds until 28 December). While a prediction takes bets, its card holds the top of the box. Chaos status and effect cards take priority when space runs out. Port chat keeps its own five-minute timeout and rotating facts. The in-game chat source never appears on Jack's monitor over the game.

Jack, 9 Dec 2026: "build this towards being a stream overlay too, so it can include sources that have the chat, alerts, potential space for a facecam, etc, both in-game and out-of-game."

This is a **plan only**. Answered 10 Dec: chat and alerts are ours (Jack has neither today), Jack makes Starting soon / Break / Ending scenes himself. (Since 26 Dec the app draws those three too: [Full-screen scenes](#full-screen-scenes).) In-battle layout **locked 10 Dec** (below). Between battles **picked 10 Dec: P2, the framed port** (below). Since 10 Dec evening every overlay part is **its own OBS browser source**, placed and sized in OBS (below: "OBS sources"). Still open: the chaos HUD (Q29).

## In-battle layout (locked 10 Dec)
At 2560×1440, measured on Jack's Latouche-Tréville screenshot. Slots keep 8 px from the game's HUD, shadow included. Jack moves the game's damage panels to the top right (between the score bar and the clock) in the game's settings.

| Slot | Cam on | Cam hidden (hotkey) | Cam off |
|---|---|---|---|
| Widget | x 8, y 8 | same | same |
| Facecam frame | x 8, y 604, 720×450 (fills the gap between our team list and own-ship panel; covers team chat) | hidden ~10 s, team chat shows | none |
| Chat | space x 445, y 1070, 415×360 (the damage panels' old spot), grows up from the bottom, 4 messages | same | the facecam's space, larger text, 5 messages |
| Alerts | x 1020, y 245, 520 wide (below the battle timers, over the sky) | same | same |

The camera is 16:10 there: in OBS, Bounding Box = the frame's size, with "Crop to bounding box" ticked.

## Between battles: framed port (picked 10 Dec, rearranged by Jack the same day)
The between-battles OBS scene ("WOWS Stream Port" on Jack's PC) shrinks the game capture to 1920×1080 at x 24, y 24. A plain background with a frame sits under it. A bar runs down the right: the ship card (or the bingo board while Bingo runs) on top, chat below it. The bottom right corner is the camera's; **with no camera (Jack has none yet) the Tonight panel goes there**. Starting positions, which `Add missing sources to OBS` uses; Jack moves them in OBS afterwards:

| Source | Starting box | Notes |
|---|---|---|
| WOWS (game capture) | x 24, y 24, 1920×1080 | Jack sizes it in OBS; the app no longer moves it |
| Overlay: background, Overlay: game frame | full canvas; frame round the game box | lowest in the scene |
| Overlay: ship card | x 1968, y 24, 568×469 | the bingo board takes this spot in M2 |
| Overlay: chat | x 1968, y 517, 568×587 | Streamer.bot chat, newest at the bottom (10 Dec); nothing shows until someone chats |
| Overlay: tonight | x 1816, y 1128, 720×288 | the camera's corner while there is no camera, level with the bottom bar (Jack, 10 Dec); it fills its source's height, so it can grow back to 720×405 |
| Overlay: bottom bar | x 24, y 1128, 1776×288 | see below |
| Overlay: info, Overlay: mode panel | not added | the older two panels; add by hand from the addresses if wanted |

**Never empty (Jack, 10 Dec: "there needs to be something in those gaps at all times and it needs to be visually interesting").** Each port part has a fallback order, built only from facts the app already has (the selector's stats snapshot, saved games, the game setup, chaos settings). No filler text and no fake activity:

| Part | First choice | Fallback |
|---|---|---|
| Ship card (`/el/card`) | the spun or locked ship, with its picture and stats | **Ship pool**: the pool's name, ship count and a bar per class (with the "pick" rule: "In port" and the classes Jack owns); while the ship spins: the spin itself, a strip of names scrolling and slowing to the winner, which then pops in the accent colour with an underline and "Next ship" for about 2 s before the full card (Jack, 11 Dec: the old reel seemed to hang on one name, then switch) |
| Side panel (`/el/chat`) | chat, while someone has spoken in the last 5 minutes | facts that rotate every 15 s with dots: **How tonight works** (mode, ship rule, battle limit, chaos timer and whether chat votes), **Spins tonight**, **Most played** (top 5 and career totals), **Ship pool** (only when the card shows a ship) |
| Corner (`/el/tonight`) | **Tonight**: "Tonight · n played · n% won", then as many of the latest battles as fit, each row filling the panel's height (number, Win/Loss/Draw, ship with "Tier X destroyer" under it, "Survived"). Once battles have replay numbers (M1b, `battle.replay`), the rows take turns every 7 s between the ship and "damage · kills · spotting"; until then they stay on the ship (Jack, 11 Dec); tonight = this game's battles in the 12 hours up to the latest one | **Last stream** (day, played, won, W/L chips, most played ship), then **Career** (battles, ships, most played) with no saved games |
| Bottom bar (`/el/topic`) | battle number, mode, next ship, results chips | Jack's channel handles, with the YouTube, Twitch and (27 Dec) Ko-fi logos (`settings.topic.youtube` / `.twitch` / `.kofi`, default @RazorwaveTV, set on the dashboard; empty hides one). They fill the bar's spare room at all times and take turns, one every 8 s with a short fade, when only one fits, and drop out only if none fits (Jack, 11 Dec: in place of career totals and "picked from"). Until the first battle ends the Combined look has no results for the middle box, so the first handle holds it and the others take turns on the right (Jack, 27 Dec) |

Code: `selector/controller.py` `career()` and `class_counts()` (in the selector's state), `live/app.py` `summarise_game()` / `last_stream()` (in the live state), `live/web/elements.js` and `elements.css`.

**Bottom bar** (`settings.topic`, set on the dashboard's Live tab, "On stream between battles"):
- **What I'm playing** (default): battle n of N (only when the game has a battle limit, otherwise "n played"), the mode, the next ship and the results so far.
- **My own text**: whatever Jack types, up to 60 characters ("Ship recommendations", "Ranked grind"); it takes the first block in place of the mode name, and the next ship, the results or the career totals still show beside it (Jack, 10 Dec: the bar was mostly empty with only the text). Shows unless Show is set to Nothing.
- Later: the current Gauntlet challenge (M3) and the chat bingo link (M5) go here too.

## Full-screen scenes
Jack, 26 Dec 2026: his countdown timer and Twitch scenes, built into the app. `/screen/starting`, `/screen/break` and `/screen/ending` are one full-canvas browser source each, in their own OBS scenes (`settings.obs` `starting_scene`, `break_scene`, `ending_scene`). They keep his artwork and fonts, not the overlay look.

- Set on the dashboard's Screens tab: title, line, line at zero, and an optional countdown to a length or a clock time. A time up to an hour ago counts as late, not tomorrow.
- The page tells the app when OBS puts its scene on stream (`obsSourceActiveChanged`), and the countdown restarts if that's ticked. One counting to a clock time carries on to the same moment.
- A screen stays up until Jack switches back, by the button on the Screens tab or in OBS. Battles starting or ending don't change the scene while one is up.
- Words and clocks are saved in `data/live/screens.json`. A countdown that ended over an hour ago is reset on start.

Code: `live/screens.py`, `live/web/screen.html`, `live/web/countdown.js`.

## Look (`/preview` → Look)
**29 Dec 2026:** a fourth style to match the alerts is planned in [Nightfall](16-overlay-look.md). The layout below doesn't change.

Jack, 10 Dec: the flat card felt "too corporate, too tryhard"; clarity matters most because people watch on phones. `settings.look` holds three choices, tried live in Preview and saved with "Use this look on stream":
- **Style:** `flat` (default, Jack's pick after trying both: the printed card, thick borders, hard shadows) or `soft` (white cards, rounded corners, a hairline edge, no shadows, bigger chat text).
- **Font:** Fredoka headings + Nunito text (default, Jack's pick, 10 Dec). Also Inter, Anton + Inter (the old one, in capitals), Nunito, Lexend, Atkinson Hyperlegible, Rubik, Outfit. Headings are in capitals only with Anton. Inter, Anton, Fredoka and Nunito are bundled in `streamui/web/fonts/` (all OFL, licence texts alongside), so the stream needs no internet for them. The other trial fonts still load from Google Fonts.
- **Framed port background:** slate, navy, plum or paper.

Code: `live/web/look.css` (the soft style, as variables and a few overrides) and `live/web/look.js` (font list, applies the choice). Since 10 Dec the ship card (`/el/card`) is drawn by us in the flat style and fills its source; it shows from the spin landing until the battle starts. The spin plays inside the card (since 10 Dec); the ship banner top right in battle still uses the selector's synthwave style. No offset shadows on any overlay part (Jack, 10 Dec: they looked cluttered over the game).

## OBS sources (one per overlay part; Jack, 10 Dec: "we dont need to rebuild controls obs already has")
- Each part is a small page that draws only itself on a clear background and scales to whatever size its OBS source is given: `/el/widget`, `/el/card`, `/el/chat`, `/el/spin`, `/el/tonight`, `/el/topic`, `/el/background`, `/el/frame`, `/el/info`, `/el/panel`. Chaos keeps `/chaos/overlay` and `/masks` (full canvas: the covers must line up with the game), and the ship banner `/banner?pos=tr`.
- The list, with each source's name, scenes and starting box, is `SOURCES` in `live/layout.py`. Dashboard → Settings → **Overlay sources**:
  - **Add missing sources to OBS** makes the browser sources that a scene lacks, at the starting box scaled to the OBS canvas, and hides the old full-screen `/overlay` and `/intermission` sources (hidden, not deleted). A source already in the scene, by name or by address, is left alone, so it can be pressed again safely.
  - The addresses, with Copy buttons, for adding a source by hand.
- Jack places and sizes everything in OBS. To use one source in both scenes: copy it in one scene, then Paste (Reference) in the other, and place it differently in each.
- `/overlay` and `/intermission` still work: they draw all of a scene's parts on one full-canvas page (`scene.html`), for anyone who prefers one source.
- **Gone:** the `/preview` layout editor, `settings.layout`, the camera and game source fields and "Save and move OBS camera/game". Settings saved by the older version load fine; the old keys are dropped.
- The live feed (`/feed`) is a WebSocket now. Browsers allow 6 ordinary connections to one address, and with a source per part that limit would stop updates; WebSockets don't count towards it.

## Principle (rule 2b)
The overlay supports the stream and isn't the show. Every slot earns its place by giving viewers a fact they need. Nothing animates for attention, nothing comments, and an empty slot shows nothing. The game and Jack come first: slots stay clear of the game's HUD zones and stay small.

## What exists now (M1)
- One OBS browser source per overlay part (above), in "WOWS Stream" (widget, chaos, ship banner, masks) and "WOWS Stream Port" (background, frame, ship card, chat, spin, tonight, bottom bar).
- `/preview` shows the parts over a screenshot with sample data (scenarios, "play 10 battles"), with the game's HUD zones marked.
- Streamer.bot already merges Twitch and YouTube chat (`chaos/chat.py` subscribes to both).

## Approach
1. **One browser source per part** (changed 10 Dec; it was slots inside two pages). Chat, alerts and the chaos HUD each become their own `/el/<name>` page and a row in `SOURCES`. Jack leaves out any he doesn't want.
2. **Placed in OBS**, not in our own editor. A new part gets a starting box in `SOURCES`; "Add missing sources to OBS" puts it there once.
3. **Facecam.** A web page can't show the camera to OBS in a way OBS can use. The slot is only a framed space in the flat style, with a border and an optional name plate, and OBS puts the camera source over it. `/preview` shows the frame's exact position and size to type into the camera's Transform in OBS.
   - **In battle:** see "In-battle layout" above (720×450 at x 8, y 604).
   - **Hide for a moment:** a hotkey and a dashboard button hide the cam for about 10 seconds so team chat shows ("if something funny happens"), then it comes back by itself. The app turns the camera source off and on in the current OBS scene (`SetSceneItemEnabled`, over the connection `live/obs.py` already has) and hides the frame with it. Jack picks the camera source in Settings → OBS scenes. Pressing it again brings the cam back early. If OBS isn't connected, the button says so and nothing else changes.
   - **Facecam on/off per stream:** a setting. With the cam off, the chat box takes the cam's slot.
4. **Chat box** (wanted, Q25: nothing shows chat today):
   - It reads from Streamer.bot through the existing client.
   - It shows the last few messages with a small platform mark (YouTube or Twitch).
   - **Where (in battle):** see "In-battle layout" above. The box is anchored at the bottom of its space and grows upwards.
   - Messages fade after a while, and no message is longer than two lines.
   - **Moderation:** a ban, timeout, deleted message or cleared chat takes the same messages off both chat boxes (Jack, 27 Dec: he banned a spammer and the message stayed). `parse_removal()` in `chaos/chat.py` reads the events, `_moderated()` in `live/app.py` removes the lines, and the dashboard can clear them all.
   - **Zero chatters:** it shows nothing at all (no label, no empty box). It never fakes activity.
   - Commands (`!vote`, `!bingo`) are hidden from the box.
   - Never in preview or dry-run for real chat. Preview uses sample lines.
5. **Alerts** (new follower, subscriber, member, super chat). Built 27 December: [Alerts](08-audience-and-chat-bingo.md#alerts-on-stream-built-27-december-2026).
   - Jack has no alert source (Q26), so ours: Streamer.bot events (YouTube and Twitch) drive flat alert cards, one at a time, a few seconds each, queued. Small sound optional.
   - Needs a check that Streamer.bot sends these events for both platforms (subscription list in `chaos/chat.py`).
   - With nothing happening, nothing shows.
6. **Chaos HUD as a slot.** The effect cards and the status strip become a movable slot. This would settle the open note that the strip sits over team chat. Proposal: give the HUD the flat style too, to match the widget (Q29).
7. **Scenes.**
   - In-game: `/overlay`.
   - Between battles: `/intermission`.
   - Starting soon, short break and ending are variants of `/intermission` chosen from the dashboard, so OBS needs no extra browser sources. Each variant shows only facts (tonight's score, the game) in the same slots: a plain "Break" or "Starting soon", never a slogan.
   - The dashboard gets a small "Scene" control: Between battles, Starting soon, Break, Ending. It changes what the page shows, not OBS's scene.
8. **Between battles with a facecam.** If Jack wants the camera between battles, it is another slot next to the two panels; he drags the panels clear of it. The mode's panel (battles or Bingo board) keeps its size, so it stays readable on stream.

9. **Between-battles panels per mode, and "selector only"** (Jack, 9 Dec: "the panels can be different depending on the mode ... and also we can only use the ship selector with no panels").
   - Each mode chooses its panels: free play lists the battles, Bingo shows its board, The Gauntlet its progress, Chat vs Me the tally. A mode with nothing useful to add shows only the info panel.
   - A game setup option, next to the ship rule: **Between battles: Panels / Ship selector only / Nothing**. "Ship selector only" hides both panels and keeps the spin and the ship card. "Nothing" leaves the port clean. It can be changed mid-game from the dashboard.
   - Chaos is not a mode of its own here: it runs inside any mode, and its HUD is the in-battle slot (item 6).
10. **Automatic switching between in-battle and between battles** (Jack, 9 Dec: "can we automate switching ... by reading replays maybe?").
   - The detection is already planned in `11-replays.md` step 1: the game writes `tempArenaInfo.json` in the replays folder when a battle loads and removes it when the battle ends. Reading it is read-only, so it stays inside the replay rules.
   - That starts and ends the battle in the app, so the phase changes by itself. What follows the phase:
     - **Decided (Jack, 9 Dec): the app switches OBS scenes**, because the facecam is bigger between battles. Built in `live/obs.py`; the single `/stream` page below is not needed for now.
     - *Was recommended:* one scene, one page. A new `/stream` page holds both `/overlay` and `/intermission` and shows the right one for the phase (in battle: widget and chaos HUD; otherwise the panels). OBS keeps one scene with the game capture and this one browser source, so nothing in OBS has to switch. It also saves a `/feed` connection.
     - **Optional: switch OBS scenes.** If Jack wants different scenes (say the facecam bigger between battles), the app asks OBS to change scene through OBS's built-in WebSocket server (Tools → WebSocket Server Settings). The password goes in `.env`, never in the repo. Scene names are typed in Settings; if OBS isn't reachable, a dashboard notice, and the stream carries on.
   - Hotkeys and buttons keep working as a fallback; whichever comes first wins.
   - Small delay on the way back: the panels appear only once the battle has ended (file removed), never during the loading screen or the battle.

## Steps
1. One OBS source per part, "Add missing sources to OBS", Tonight panel: **done 10 Dec** (above; replaced the layout editor built earlier that day). Still to do: give the chaos HUD and the ship banner element pages of their own sizes (today both are full-canvas sources; Q29).
2. Overlay hotkeys and dashboard buttons, working in battle and between battles; camera source picker in Settings:
   - **Hide cam:** OBS camera source off for about 10 seconds, then back (press again to bring it back early).
   - **Cam to corner:** between battles, the cam drops to the bottom left (640×360 at x 8, y 822) so menus at the top show; press again to put it back.
   - **Hide overlay:** everything of ours (cam included) off until pressed again; the dashboard shows an 'Overlay hidden' notice.
3. Scene variants of `/intermission` and the dashboard Scene control.
4. Chaos HUD in the flat style.
5. Chat box from Streamer.bot, with the zero-chatter state; it moves to the cam's slot when the facecam is off.
6. Alerts: our own flat cards from Streamer.bot events, below the battle timers.
7. "Between battles" option (Panels / Ship selector only / Nothing): **done**. Per-mode panels as each mode lands.
8. OBS scene switching on battle start/end: **done** (hotkeys and buttons today; automatic once `11-replays.md` step 1 lands).

## Tests
- Every source fits the stage, names and addresses are unique, and each scene's list matches `SOURCES` (`tests/test_layout.py`). Adding sources twice adds nothing; a missing scene is an error (`tests/test_obs.py`).
- Settings saved by the layout-editor version still load.
- The chat box hides commands, shows nothing with no messages, and preview never reads real chat.
- The scene variant changes only the page, never the game.

## Accept when
- Jack lays out both scenes in OBS from the added sources, and every part stays sharp and in proportion at 2560×1440 and 1080p.
- With zero chatters, nothing looks empty or broken.
- Switching Scene on the dashboard changes the between-battles page within a second.
