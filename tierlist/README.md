# Tier list desk

Double-click `start_tierlist.bat` or run `uv run python -m tierlist`. Keep the console running and open the [desk](http://127.0.0.1:8770/) in Chrome. Add the [recording view](http://127.0.0.1:8770/obs) as an OBS browser source at 1920×1080 or 2560×1440. Both views follow one active list. The tool does not edit OBS scenes.

## Recording

For direct browser recording, open [Record](http://127.0.0.1:8770/record) in Chrome and press **F11** to hide the tabs and address bar. In OBS select the Chrome window in **Window Capture** and enable **Capture Cursor**. Use just that capture or the separate browser source. Both show ship images alongside names, tiers and classes in Rankings.

1. Set up the list on the desk and click **Record** to open the [recording page](http://127.0.0.1:8770/record) in Chrome. Use this page for deliberation and ranking. The [OBS source](http://127.0.0.1:8770/obs) mirrors the pointer, tier highlights and queue scrolling. Only the recording page sends pointer positions. Leave one recording tab open. For window capture instead, use the recording page with cursor capture enabled. Press **M** to mark the start. Shortcuts work while the page has focus.
2. Rank the current entry with **S A B C D F**, click a coloured button or drag a card to a row. Click any queued or ranked entry to bring it up. Search includes placed entries. **Ctrl+Z** reverses the last placement.
3. **Open vote** accepts a letter or a command such as `!s` from YouTube and Twitch via Streamer.bot. The latest vote per account on each platform counts. **Reveal votes** closes voting. Placing the current entry also closes voting and saves the chat verdict. Switching cards abandons an open vote. Ties show all winning letters and are excluded from the agreement count. Ranking works with no chat. The listener uses `STREAMERBOT_PASSWORD` and optional `STREAMERBOT_URL` (default `ws://127.0.0.1:8080/`). It sends no chat messages.
4. OBS shows the current card, tier buttons, queue and up to seven recent placements per row. From the desk, **Show board on OBS** reveals the entire list, also shown automatically at completion. **OBS close-up** pages through one tier, 18 entries at a time. A new selection returns to the card view. Personal statistics, chat connection status and production controls stay on the desk.
5. **Export PNG** saves all placed entries in a 3,840-pixel-wide board. Height grows as needed. **Edit tiers** changes captions without changing shortcuts.
6. Switch saved lists in the header. **New list** creates an independent copy of a template, or use Custom names with one entry per line. Exact ship names use local artwork and stats. Maps and other text entries omit ship fields.

## Data and testing

- Rankings, labels and undo history are saved to `data/tierlist/boards.json`. Open votes are transient. JSONL logs in `data/tierlist/logs` contain wall time and seconds from process start. Align the first marker with your recording.
- Run `uv run python -m tierlist --practice --port 8772` for separate practice lists and logs without chat. Use one process per save directory.
- The app reads the selector's cached garage, overrides and latest local random battle snapshot at startup. Refresh via the selector and restart the desk to pick up changes. A missing catalogue leaves the Santa template usable with name, class and tier. Wargaming images are cached locally under `data/tierlist/art` and shared with practice. No game login is needed to rank.
- The [2026 event](https://worldofwarships.eu/en/news/sales-and-events/new-year-1511/) has 143 standard entries. The [drop list](https://www.wows-recruitment.com/2026/11/santa-gift-containers-2026.html) is grouped into 48 Uncommon, 53 Rare and 42 Epic. The [Armory](https://armory.worldofwarships.com/en/category/new_year_containers/5000008337/) lists seven Golden Gift ships. Golden versions count separately. New Jersey Battle Forged is in a separate replacement container and is excluded. Ship IDs, display names, classes and tiers come from the local Wargaming catalogue.
