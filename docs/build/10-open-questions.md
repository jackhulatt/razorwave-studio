# 10: Open questions for Jack

Ask before the milestone that needs the answer. Record the answer and date here. Proposed defaults in brackets.

## Before M1
1. **Package/app name** [`live`, launcher `start_live.bat`; any plain name Jack prefers]
2. **Does the in-battle HUD (chaos effects, reels) move to the flat printed-card style**, or keep synthwave while mode screens use the flat style? [Build mode UI flat with shared tokens; decide on the HUD after seeing both in preview]
3. **Where does the in-battle mode widget sit?** [Right side, under the enemy team list; verify against a 1440p battle screenshot]
4. **Hotkeys** for start battle / end battle / tick square [propose free Ctrl+Alt combinations that don't clash with F5–F12 already in use]
5. **Screenshots for preview mode**: Jack to supply a few 1440p battle and port screenshots

## Before M1b (replays, see `11-replays.md`)
19. **Automatic start/end**: start and end battles from the replays folder, or only fill in the ship and result? [automatic, with a setting to turn it off]
20. **Which battle types count** [random, ranked, co-op; training rooms off]
21. **Stats on the result form**: which ones matter (damage, kills, spotting, potential damage, ribbons…)? [damage and kills; more if the spike shows they're reliable]
22. **Stats on stream**: show anything from replays on the overlay/intermission? [nothing at first; candidates: damage per battle box, game total]
23. **Achievements via the Wargaming API**: probably not needed now (achievements are in the replay, live and in the results). [skip]

## Before the stream layout (see `12-stream-layout.md`)
24. **Facecam in-game**: on screen during battles? Where, and how big (or none)?
25. **Chat**: what shows chat on stream today (a Streamer.bot overlay, a third-party widget, nothing)? Should ours replace it or just leave room?
26. **Alerts**: what shows follows/subs/members/super chats today? Keep it (we leave space) or ours later?
27. **Facecam between battles**: wanted on the between-battles screen? Which side?
28. **Scenes**: which OBS scenes do you use (starting soon, break, ending, others)? Should they come from the app?
29. **Chaos HUD**: move it to the flat style and make it movable like the widget? (This also settles the strip over team chat)


## Before M2 (Bingo)
6. **Paper test results**: which squares were fun, forgotten, too easy, impossible; is 10 battles right; was switching ships fun? (Jack is testing the cards in `reference/`)
7. **Ticked-square style** on the board (bold black check vs diagonal stamp vs fill)
8. **Random Ship Bingo ship pool** [selector preset "any"; allow choosing a preset at game setup]. *Built for every mode (9 Dec): "Ships" rule and "Ship pool" at New game*

## Before M3 (Gauntlet)
9. **Stage ladder** and whether the final stage offers "pick one of two" [yes]
10. **Safety valve** [checkpoint at stage 3; configurable]

## Before M4 (Chat vs Me)
11. **Scoring values and target** [as in `07`, first to 20]
12. **Meter economics** (fill rate, costs) [tune in preview simulate]

## Before M5 (chat bingo)
13. **Domain/subdomain** for the public page
14. **Automatic marking from Jack's ticks, or viewers mark their own?** [automatic]
15. **Streamer squares** on viewer cards? [optional, off by default]
16. **Rewards**: shoutouts + leaderboards only, or also Twitch channel points? [shoutouts + leaderboards only]
17. **Data retention** for viewer cards [30 days]

## Answered
### Replay spike (Jack, 9–10 Dec 2026; details in `11-replays.md`)
- **Q18 / Q33 Replays folder:** recording is on. Files are in a per-version subfolder, `replays/15.11.0.0/`. Yes: `tempArenaInfo.json` appears at battle start, and `temp.wowsreplay` holds the battle live (readable, no lock); at the end the temp file goes to 0 bytes and the finished replay appears straight away
- **Parser:** our own decoder from the game's `.def` files (extracted by Jack each patch into git-ignored `wows-defs/`), not a third-party parser
### Scene switching (Jack, 9 Dec 2026)
- **Q32 Switching:** "the app switches OBS scenes, bc the facecam would be bigger between battles." Built: Settings → OBS scenes (on/off, Check OBS, in-battle and between-battles scene, Switch now). Start battle switches to the in-battle scene; End battle and Cancel switch back. Password in `.env` as `OBS_WEBSOCKET_PASSWORD`. Off by default. The automatic start/end still waits on Q33
- **Between battles option** (from the same message): Panels / Ship selector only / Nothing, on the Game tab; changes the stream straight away and carries over to the next game
### M0 session (Jack, 9 Dec 2026)
- **Q1 Package/app name:** `live` (`python -m live run`, launcher `start_live.bat`)
- **Q2 In-battle HUD style:** decide after seeing both in preview. Build mode UI in the flat style with shared tokens; the chaos HUD stays synthwave until then
  - **Decided (Jack, 9 Dec): flat card style**, easier for viewers to read. Flat is now the default for the mode widget; synthwave stays as an option. The chaos HUD itself (effect cards, status strip) is still synthwave
- **Q3 Mode widget position:** not fixed yet. Jack will send in-game screenshots showing where the WoWS HUD elements sit, and is open to resizing or rearranging his game HUD if that gives a better layout. **Our widgets must be movable** (position is a setting, not hard-coded)
- **Q4 Hotkeys:** Ctrl+Alt+F1 start battle; Ctrl+Alt+F2 end battle (opens the result form); Ctrl+Alt+F3 reserved for "mark a moment" in the event log. How to tick a specific square by hotkey is decided in M2
  - Screenshots received in chat (9 Dec, two battles, ears on). At 1440p: team lists top-left/top-right (y ≈ 205–590), minimap bottom-right (from y ≈ 860), team chat left (y ≈ 950–1020), ammo/consumables bottom centre. The clear strip between the enemy list and the minimap is where the **kill feed** appears, so it is off limits. Jack is fine with widgets in the **top corners**. **Default widget spot: top-left corner, above our team list (x ≈ 20–460, y ≈ 20–190)**, because the ship banner already sits top-right. Movable: drag it in `/preview` ("Move widget", then "Use this spot on stream") or type x/y in the dashboard's Settings tab
- **Q5 Preview screenshots:** battle layout seen (above). Still needed: the full-resolution 2560×1440 files saved in `data/live/preview/` (git-ignored; the repo is public), plus one or two **port** screenshots. Neutral grid until then
- **Q6 Paper test results:** pending (not needed for M1; ask again before M2)
- **Q7 Ticked-square style:** decide in preview. Build the options (bold check, diagonal stamp, solid fill) as a setting and let Jack pick there
- **Q8 Random Ship Bingo ship pool:** selector preset chosen at game setup, defaulting to "any"
- **New: what `/` serves on 8765:** the **control dashboard** (as in `03`). Jack repoints the chaos HUD OBS source from `/` to `/overlay` once
- **New: selector OBS sources on 8766:** no listener on 8766. Jack repoints the selector's `/spin`, `/card`, `/banner` sources to 8765 once when switching to the new app

### Overlay principle (Jack, 9 Dec 2026)
- "a clean overlay that is supplementary and gives the information the viewer needs, not taking away from the stream itself". The overlay shouldn't be the attraction or give unnecessary commentary. Now rule 2b in `00-context.md`. Applied: between-battles placeholder and filler text removed ("Tonight", "That's the lot", "Not picked yet", "No battles yet"); the kicker shows only progress ("Battle 4 of 10")

### Free play and ships (Jack, 9 Dec 2026)
- Between-battles screen: drop the "N battles, no rules. Just playing." line and keep "Free play". The left column is shared by every mode; the right panel belongs to the mode (Bingo puts its board there instead of the battle boxes)
- Ship rule at game setup for any mode, set from the dashboard: **My pick** (no selector; Jack types the ship on the result form), **Spin every battle** (the lock clears at End battle, so Jack can spin the next ship while filling in the form), **Spin once, keep the ship**. Plus a ship pool (selector preset), applied only when the game starts
- Build towards a full stream overlay: chat, alerts, facecam space, in-game and out-of-game scenes. Plan in `12-stream-layout.md`; questions 24–29

### Jokes and the between-battles screen (Jack, 9 Dec 2026)
- Q30: the ship-card joke lines are gone (presets, card and control page). The chaos cover lines stay, because there the joke is the effect
- Q31: between battles is no longer a full scene. It is flat panels over the port, so the stream stays visible: an info panel (game, battle count, next ship, score) and the mode's panel (battles list in free play, the Bingo board later). Both are moved in `/preview` and saved as `layout.intermission.info` / `.panel`. The default spots are placeholders in the side margins until Jack drags them over his own port

### Replays (Jack, 9 Dec 2026)
- **The app may read the WoWS replays folder** (`tempArenaInfo.json` and `.wowsreplay` files) to pick up battle start/end, ship, map, result and stats. Read-only: never write to, move or delete game files; no mods, no game memory, no input. Parsed results only fill in the result form; Jack confirms. Plan in `11-replays.md` (milestone M1b)

### Earlier
- One program running as admin: **yes** (Jack, 8 Dec)
- Modes to build: Bingo, The Gauntlet, Chat vs Me; drop the random mission generator and "chat gives orders" modes (Jack, 8 Dec)
- Naming: low-key, no naval theming; "Chat vs Me" instead of "Chat vs Captain" (Jack, 8 Dec)
- Visual style for mode boards: flat printed-card style in `reference/` (Jack, 8 Dec)
- Bingo should be class-specific and work with the ship selector (Random Ship Bingo) (Jack, 8 Dec)
- Chat bingo for viewers, hosted on the VPS (Jack, 8 Dec)
