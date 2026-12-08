# 03: Web interface, OBS sources and preview mode

## Control dashboard (`/`), on Jack's second monitor in Firefox
Clean, functional, fast to use mid-stream. Big buttons for the things he presses during a game; everything else tucked away.
- **Top bar (always visible):** current mode, session state (ready / running / paused / finished), battle counter ("Battle 4/10"), **Start battle / End battle**, pause, **kill switch** (chaos)
- **Tabs:**
  - **Game**: pick a mode, set it up (class, battle count, safety valves…), start/reset; then the live mode panel: tick bingo squares, pass/fail a Gauntlet stage, play/approve cards in Chat vs Me
  - **After battle**: the quick result form that opens when a battle ends (win/loss, survived, objectives done; see `04`)
  - **Handicaps & effects**: active effects, fire one manually, chaos settings and pace presets (move the existing chaos control features here)
  - **Ship selector**: the existing selector controls (filters, presets, spin, lock in)
  - **Audience**: sabotage meter, current vote, chat suggestions waiting for approval, recent commands
  - **History**: past games and leaderboards
  - **Settings**: sounds, chat posting, overlay positions, content files reload
- Keyboard hotkeys for in-battle actions (keep the existing F5–F12 assignments; propose new ones for start/end battle and ticking)

## OBS browser sources: the same three for every mode
Jack sets these up once; they change content with the mode.
1. **`/overlay`** (2560×1440 canvas, transparent): the in-battle layer
   - Existing chaos zones stay: effects/handicaps block left over the team chat, reel/votes/toasts top centre (measured around the WoWS battle HUD; see `chaos/web/overlay.html`)
   - One **compact mode widget**: mini bingo board + score + battles left / Gauntlet 5-stage bar + current stage / Me vs Chat score + meter. Position to agree with Jack (suggestion: right side under the enemy team list)
   - Ship banner (locked ship) when a mode uses the selector
2. **`/intermission`** (full screen, opaque): between battles, in port/queue
   - Full bingo board with ticked squares and score; Gauntlet ladder; Me vs Chat scoreboard and next card; ship spin + ship card; end-of-game summary
   - Doubles as B-roll for edited videos
3. **`/masks`**: the chaos cover mirror (unchanged; Game Capture can't see the covers)

## Preview mode (`/preview`)
For designing, testing and showing Jack without WoWS running or going live:
- Renders `/overlay` and `/intermission` inside a 16:9 frame at true resolution (scaled to fit), over a **WoWS battle screenshot / port screenshot** background (Jack supplies a few 1440p screenshots; fall back to a neutral grid)
- **Scenario switcher**: pick a mode and a state (fresh board, mid-game, one away from a line, line just completed, Gauntlet stage 4 failed, sabotage incoming, chat bingo winner…) driven by fixture data, no real session needed
- **Simulate**: a button that plays a fake 10-battle game at speed (random ticks, results, effects) so animations, sounds and layouts can be checked end to end
- Toggles: 1440p / 1080p, show HUD-safe zones, sounds on/off
- Preview never touches input hooks or posts to chat (same safety as chaos dry run)

## Visual design
Two looks exist; reconcile them before building UI:
- **In-battle HUD (chaos today):** synthwave (navy #0b0c26, cyan #2de2ff, magenta #ff2fa0, sunset gradient) + Anton, branded panels
- **Approved for the modes (Jack, 8 Dec):** a **flat printed-card style**, plainer and more general-audience (DougDoug-like), but tidy and not generic. Reference: `reference/bingo-card.html` and the PNGs
  - Off-white background #f3eee5, no textures
  - The board is one solid grid: 5px black outer border, 4px black gridlines, one hard 10px offset shadow; no gaps, no rounded tiles
  - Flat pastel fills by difficulty: easy #c3effc, medium #ffe7a0, hard #ffc4df, very hard #ffc9a1, good luck #d8ccff; the centre square solid black with white text
  - Identical structure in every square: title top-left (Inter 900, ~25px at 1080p), optional one-line note bottom-left (Inter 600, 15px), optional class tag bottom-right (black block, white caps, "DD ONLY")
  - No point numbers on squares (colour carries difficulty; points appear only in the legend)
  - Side panel on one left edge: magenta letter-spaced kicker, "BINGO" in solid black Anton, one-line dry subtitle, rule line, small grey letter-spaced section labels, numbered rules in black squares, swatch legend, battle boxes, SCORE bar
  - Only accent: magenta #ff2fa0; type and lines #151515; fonts Anton + Inter (bundle Inter in `streamui/web/fonts`, OFL)
- Jack's feedback that shaped it: "everything needs to align, neat and tidy", "the number isn't needed bc they're already colour coded", "it still looks generically generated" (earlier drafts with rounded tiles, dot grids and badges were rejected)
- **Open question:** does the in-battle HUD move to the flat style too? (`10-open-questions.md`). Until answered, build new mode UI in the flat style with shared tokens so the HUD can switch later with a theme change, not a rewrite
- Motion: short and purposeful (a square stamping in, a stage bar filling, a line lighting up). Sounds through `streamui/web/sounds.js`
- Readability: test at 1080p stream output; minimum text sizes for the overlay widget
