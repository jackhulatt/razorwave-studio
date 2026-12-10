# 12: Stream layout (chat, alerts, facecam, scenes)

Jack, 9 Dec 2026: "build this towards being a stream overlay too, so it can include sources that have the chat, alerts, potential space for a facecam, etc, both in-game and out-of-game."

This is a **plan only**. It needs Jack's answers (Q24–Q29 in `10-open-questions.md`) before any code, because it depends on his OBS setup.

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
4. **Chat box** (optional; it only makes sense if Jack doesn't already show chat):
   - It reads from Streamer.bot through the existing client.
   - It shows the last few messages with a small platform mark (YouTube or Twitch).
   - Messages fade after a while, and no message is longer than two lines.
   - **Zero chatters:** it shows nothing at all (no label, no empty box). It never fakes activity.
   - Commands (`!vote`, `!bingo`) are hidden from the box.
   - Never in preview or dry-run for real chat. Preview uses sample lines.
5. **Alerts** (new follower, subscriber, member, super chat):
   - If Jack already uses an alerts service, the slot is only a reserved space so nothing of ours sits under it.
   - If not, Streamer.bot events could drive simple flat alert cards later. Not in the first pass.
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
1. Layout settings and slots in both pages (frame only): facecam frame, chaos HUD position. Drag and save in `/preview`, with coordinates shown.
2. Scene variants of `/intermission` and the dashboard Scene control.
3. Chaos HUD in the flat style.
4. Chat box from Streamer.bot (if Q25 says so), with the zero-chatter state.
5. Alerts slot (reserved space first; our own cards only if Jack asks).
6. "Between battles" option (Panels / Ship selector only / Nothing): **done**. Per-mode panels as each mode lands.
7. OBS scene switching on battle start/end: **done** (hotkeys and buttons today; automatic once `11-replays.md` step 1 lands).

## Tests
- Layout settings are checked (unknown slot, out-of-range sizes) and saved. Old settings files get the defaults.
- `/feed` count stays at one per page with all slots on.
- The chat box hides commands, shows nothing with no messages, and preview never reads real chat.
- The scene variant changes only the page, never the game.

## Accept when
- Jack lays out the in-game and between-battles scenes in `/preview`, puts his camera over the frame in OBS, and it lines up at 2560×1440 and 1080p.
- With zero chatters, nothing looks empty or broken.
- Switching Scene on the dashboard changes the between-battles page within a second.
