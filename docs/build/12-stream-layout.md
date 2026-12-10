# 12: Stream layout (chat, alerts, facecam, scenes)

Jack, 9 Dec 2026: "build this towards being a stream overlay too, so it can include sources that have the chat, alerts, potential space for a facecam, etc, both in-game and out-of-game."

This is a **plan only**. Answered 10 Dec: chat and alerts are ours (Jack has neither today), Jack makes Starting soon / Break / Ending scenes himself. In-battle layout **locked 10 Dec** (below). Between battles **picked 10 Dec: P2, the framed port** (below); Jack arranges it himself in the layout editor. Still open: the chaos HUD (Q29).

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
The between-battles OBS scene shrinks the game capture to 1920×1080 at x 24, y 24. `/intermission` paints a plain background with a hole there. A bar runs down the right: the ship card (or the bingo board while Bingo runs) on top, chat below it at half the bar's height. A bigger camera sits in the bottom right corner and overlaps the game's corner a little, so the camera source must sit above the game capture in OBS. Defaults, all movable:

| Box | Default | Notes |
|---|---|---|
| Game (framed) | x 24, y 24, 1920×1080 | where OBS puts the game capture |
| Ship card | x 1968, y 24, 568×469 | the selector's card, scaled to the box width |
| Bingo board | x 1968, y 24, 568×469 | same spot as the ship card; comes with Bingo (M2), when the board takes the spot and the card steps aside |
| Chat | x 1968, y 509, 568×486 | half the bar; grows up from the bottom; only whole messages shown |
| Camera | x 1816, y 1011, 720×405 | overlaps the game's bottom right corner by 128×93 (the end of the ship carousel) |
| Bottom bar | x 24, y 1128, 1776×288 | see below |
| Alerts | x 484, y 140, 1000×120 | over the game, under the tabs |
| Ship spin | x 574, y 120, 820×820 | only while the ship spins |
| Info panel, mode panel | off | the older two panels; switch on in the editor if wanted |

Untick "Framed port" in the editor to go back to overlays on the full-size port.

**Bottom bar** (`settings.topic`, set on the dashboard's Game tab):
- **Current activity** (default): battle n of N (only when the game has a battle limit, otherwise "n played"), the mode, the next ship and the results so far.
- **My own text**: whatever Jack types, up to 60 characters ("Ship recommendations", "Ranked grind"); replaces the activity until he switches back. Shows unless Between battles is set to Nothing.
- Later: the current Gauntlet challenge (M3) and the chat bingo link (M5) go here too.

## Look (`/preview` → Look)
Jack, 10 Dec: the flat card felt "too corporate, too tryhard"; clarity matters most because people watch on phones. `settings.look` holds three choices, tried live in Preview and saved with "Use this look on stream":
- **Style:** `flat` (default, Jack's pick after trying both: the printed card, thick borders, hard shadows) or `soft` (white cards, rounded corners, a hairline edge, no shadows, bigger chat text).
- **Font:** Fredoka headings + Nunito text (default, Jack's pick, 10 Dec). Also Inter, Anton + Inter (the old one, in capitals), Nunito, Lexend, Atkinson Hyperlegible, Rubik, Outfit. Headings are in capitals only with Anton. Inter, Anton, Fredoka and Nunito are bundled in `streamui/web/fonts/` (all OFL, licence texts alongside), so the stream needs no internet for them. The other trial fonts still load from Google Fonts.
- **Framed port background:** slate, navy, plum or paper.

Code: `live/web/look.css` (the soft style, as variables and a few overrides) and `live/web/look.js` (font list, applies the choice). The selector's card and spin (`/card`, `/spin`) still use their own synthwave style, and so does the ship banner top right in battle; they don't follow the look yet.

## Layout editor (`/preview` → Edit layout)
- Every box of the current screen (in battle / between battles) is drawn on the preview. Click to pick one; drag to move; 8 handles to resize. Shift keeps the shape, Alt stops snapping, arrow keys nudge (Shift: 10 px).
- Snaps to the screen's edges and middle, and to the edges and middles of the other boxes that are on (green guide lines).
- Side panel: tick boxes to switch each box on or off for that screen, exact X / Y / Width / Height, "Make 16:9" for the camera and game.
- **Use on stream** saves that screen's layout (`settings.layout.battle` / `.between`, checked by `live/layout.py`). **Undo changes** goes back to the saved one; **Defaults** shows the defaults (save to keep them).
- **Save and move OBS camera/game** saves, then moves the camera source (and, between battles, the game capture) in the matching OBS scene to the boxes, scaled to the OBS canvas: the camera with "Crop to bounding box", the game fitted inside. The source names are set on the dashboard (Settings → OBS scenes). A source left empty isn't touched.
- Sample chat, alert and camera fill show in Preview only (a tick box turns them off); on stream, chat and alerts stay empty until step 5 and 6 land.
- Boxes that scale (widget, info, mode panel, ship card, ship spin) keep their shape: the width sets the size and the height is room to grow. Bingo boards get a box the same way when M2 lands.

## Principle (rule 2b)
The overlay supports the stream and isn't the show. Every slot earns its place by giving viewers a fact they need. Nothing animates for attention, nothing comments, and an empty slot shows nothing. The game and Jack come first: slots stay clear of the game's HUD zones and stay small.

## What exists now (M1)
- `/overlay`: in-battle source, 2560×1440. It holds the chaos HUD, the ship banner and the mode widget. The widget can be moved in `/preview` and its position is saved in settings.
- `/intermission`: between-battles source, transparent, over the port (game capture underneath; Q31). Two flat panels: the info panel, shared by every mode (game, battle count, next ship, score), and the mode's panel (`PANELS[kind]` in the page). Free play lists the battles played, and Bingo will put its board there (see `05-mode-bingo.md`). Both are already movable slots: `layout.intermission.info` and `.panel` in settings, dragged in `/preview`.
- `/preview` shows both pages over a screenshot, with the game's HUD zones marked.
- Streamer.bot already merges Twitch and YouTube chat (`chaos/chat.py` subscribes to both).

## Approach
1. **Slots inside the two pages, not new browser sources.**
   - Every OBS browser source is a page with its own `/feed` connection, and the browser allows only 6 to one host.
   - So chat, alerts, the facecam frame and the chaos HUD become slots inside `/overlay` and `/intermission`.
   - A slot can still be switched off when Jack keeps a tool he already uses.
2. **Slots work like the widget.**
   - Each slot has a name, x/y/w/h and on/off, stored per scene in settings: `layout.overlay.*`, `layout.intermission.*`.
   - Slots are dragged and resized in `/preview`, with "Save layout".
   - `clean_settings` only takes known keys, so the defaults go in `DEFAULT_SETTINGS` first.
3. **Facecam.** A web page can't show the camera to OBS in a way OBS can use. The slot is only a framed space in the flat style, with a border and an optional name plate, and OBS puts the camera source over it. `/preview` shows the frame's exact position and size to type into the camera's Transform in OBS.
   - **In battle:** see "In-battle layout" above (720×450 at x 8, y 604).
   - **Hide for a moment:** a hotkey and a dashboard button hide the cam for about 10 seconds so team chat shows ("if something funny happens"), then it comes back by itself. The app turns the camera source off and on in the current OBS scene (`SetSceneItemEnabled`, over the connection `live/obs.py` already has) and hides the frame with it. Jack picks the camera source in Settings → OBS scenes. Pressing it again brings the cam back early. If OBS isn't connected, the button says so and nothing else changes.
   - **Facecam on/off per stream:** a setting. With the cam off, the chat box takes the cam's slot.
4. **Chat box** (wanted, Q25: nothing shows chat today):
   - It reads from Streamer.bot through the existing client.
   - It shows the last few messages with a small platform mark (YouTube or Twitch).
   - **Where (in battle):** see "In-battle layout" above. The box is anchored at the bottom of its space and grows upwards.
   - Messages fade after a while, and no message is longer than two lines.
   - **Zero chatters:** it shows nothing at all (no label, no empty box). It never fakes activity.
   - Commands (`!vote`, `!bingo`) are hidden from the box.
   - Never in preview or dry-run for real chat. Preview uses sample lines.
5. **Alerts** (new follower, subscriber, member, super chat):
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
1. Layout settings and slots in both pages, with the layout editor in `/preview` and OBS camera/game placement: **done 10 Dec** (above). Still to do here: a box for the chaos HUD (it has to leave the cam's space; Q29) and the ship banner (`/banner?pos=tr`, which may sit where the damage panels move to).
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
- Layout settings are checked (unknown slot, out-of-range sizes) and saved. Old settings files get the defaults.
- `/feed` count stays at one per page with all slots on.
- The chat box hides commands, shows nothing with no messages, and preview never reads real chat.
- The scene variant changes only the page, never the game.

## Accept when
- Jack lays out the in-game and between-battles scenes in `/preview`, puts his camera over the frame in OBS, and it lines up at 2560×1440 and 1080p.
- With zero chatters, nothing looks empty or broken.
- Switching Scene on the dashboard changes the between-battles page within a second.
