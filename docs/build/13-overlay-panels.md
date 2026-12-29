# 13: Overlay panels by mode, Jack's own text, and a new look

Jack, 10 Dec 2026, after seeing the never-empty port scene: "the layout itself looks good, and I like the rotating panel cards. we just need to make sure this will always tie in with the mode selected, and that there's options for me to customise the text displayed … i'm not so much of a fan of the styling and stuff like that with colours and fonts."

## Stream test follow-up

Proposed order after Sunday's stream (13 Dec 2026). Keep the existing layout. Check each change in Preview at actual OBS source sizes and have Jack try it on Windows before merging.

1. **Match map names.** The replay reader currently formats internal identifiers. In the installed English catalogue (`res/texts/en/LC_MESSAGES/global.mo`), all 23 distinct maps sampled from recent replays have matching keys. Use the upper-case `IDS_SPACES/<identifier>` key from either header field. For example, `57_RioDeJaneiro` is Raider's Bay, `16_OC_bees_to_honey` is Hotspot and `28_naval_mission` is Tears of the Desert. Resolve once for the widget, dashboard and replay statistics. Keep the existing formatter as a fallback for unknown maps or missing files. Test both header formats and the fallback. Keep game files local and read-only.
2. **Fit the content.** Reproduce Sunday's bottom-right port topic at Jack's saved size. The bar currently shrinks all three boxes together down to 60% and still clips. Fit the topic independently, allowing two lines. In the 430×150 battle widget give the map its own line when needed, dropping the battle counter first. Test a 60-character topic, a long unbroken word, long map and ship names together, loaded fonts and a full stats rotation. Keep neighbouring boxes steady. If text cannot fit readably, warn in Preview before applying it.
3. **Tailor each stream.** Start with Free Play. Give Jack an On stream editor with a live preview, editable headings and topic, custom cards, visibility, order and timing. Try named presets within a mode so two Free Play streams can have different line-ups. Verify switching presets restores both text and card choices without restarting OBS or resetting session stats. Use the mode interface below as new modes arrive.
4. **Compare visual styles** with the same long examples in each mock-up. Choose fonts and colours after testing readability.

The following sections describe the original proposal.

## 1. Panels come from the mode
Today the fact pages are hard-coded in `live/web/elements.js` (`factPages`) and only know free play. Bingo (M2), The Gauntlet (M3) and Chat vs Me (M4) each need their own.

- **Each mode class says what to show.** A new method `panels(state) -> list[Page]` in `live/modes/`, next to the rules it already owns. A page is plain data: `{key, kicker, big, lines[], list[(name, value)], bars{label: n}, chips[]}`. The app puts the list in the live state; the side panel only draws it. So the rules live in Python and get tests, and the page code stays one generic renderer.
- **Shared pages** any mode can include: How tonight works, Spins tonight, Most played, Ship pool, Last stream.
- **Mode pages** (examples, settled when each mode is built):
  - Free play: as now.
  - Bingo: squares done / lines, the squares still open, the current class lock.
  - The Gauntlet: current stage and challenge, resets so far, best stage ever.
  - Chat vs Me: the tally, cards played, the meter.
- **The corner and the bottom bar** follow the same idea: the mode gives a `corner` and `bar` summary (Bingo's corner could be the mini board), with Tonight / Last stream / Career as the fallback.
- **Accept when:** switching mode with New game changes the pages straight away, and every mode shows something with zero chatters before battle 1.

## 2. Jack's own text and choices
On the dashboard, a new **On stream** page (it replaces "On stream between battles" on the Live tab):

- **Side panel:** a list of the pages for the current mode. For each, a show/hide switch and an editable heading (e.g. "How tonight works" → "Tonight's rules"). Drag to reorder. Seconds per page (default 15).
- **Own pages:** Jack adds pages of his own: a heading and up to 3 short lines (e.g. "Ship recommendations" / "Type !ship in chat"). They rotate with the rest. Saved per mode, so a Bingo night keeps its own.
- **Corner and bottom bar:** pick what shows (Tonight / Last stream / Career / the mode's summary / own text). The bar's own text stays as now (up to 60 characters).
- **Rules kept:** facts are computed, never typed over (Jack edits headings and his own pages, not numbers); length limits so nothing cuts off; British English is Jack's text, ours stays British English; no prizes by chance.
- Preview shows the change before it goes live, the same as the look settings.
- **Accept when:** Jack renames a heading, hides a page and adds an own page, and OBS shows it within a second without a refresh.

## 3. A new look (colours and fonts)
Jack doesn't like the current colours and fonts (flat Fredoka/Nunito, pink headings, black borders). Before building, settle the direction:

- Claude makes **3 or 4 looks** of the same port scene as one mockup page Jack can click through (different fonts, colours, borders, panel backgrounds, including a dark see-through one that sits over the game).
- Jack picks one (or mixes), and it becomes a look in `settings.look` with the existing Preview trial ("Use this look on stream").
- Everything on stream follows it: widget, card, side panel, corner, bar, and the ship spin, ship banner and chaos HUD, which still have the old synthwave style.
- **Accept when:** both OBS scenes use the chosen look and no part keeps the old style.

## 4. Ideas from Jack's first replay test (11 Dec 2026)
- **In-battle widget:** no shadow or 3D, like the port panels. "Battle 1" and the results boxes aren't much use to a viewer mid-battle; show what is: the ship with tier and class, map and battle type, what's at stake in the mode, the chaos effect. Plan and mock up before building (Jack: "no code now")
- **"Last battle" card** in the rotating side panel after a battle: ship, result, damage, kills, spotting (from `battle["replay"]`, M1b step 2). Jack's own numbers only. Planned in [16](16-overlay-look.md#last-battle-for-warships)

## Branch
M1 and the core M1b replay work have merged. Use a dedicated milestone branch for overlay work.
