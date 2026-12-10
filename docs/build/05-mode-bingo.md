# 05: Bingo (build first)

"I have 10 battles to complete a random World of Warships bingo card."

## Rules (defaults, all configurable)
- 5×5 board, 25 unique objectives, **"Survive a battle" in the centre**
- **10 battles**. A square counts if it happens within a single battle. Each square only needs doing once
- Points: easy 1, medium 2, hard 3, very hard 5, "good luck" 8
- Bonuses: each row +5, each column +5, each diagonal +10, full house +25
- The game ends after the last battle; final score = squares + bonuses

## Variants
- **Destroyer / Cruiser / Battleship Bingo**: board drawn from that class's pool. Rule shown: "Any ship in the class. Switch whenever."
- **Random Ship Bingo** (Jack's favourite twist): before every battle the **ship selector spins** a ship (selector filters/presets apply, e.g. "any", "worst ships"), and Jack must play it. The board mixes universal squares with **class-locked squares** ("DD ONLY", "BB ONLY", "CA ONLY") that only count in that class, so the wheel decides whether he can chase them
- Later: Impossible Bingo (harder pool), Five-Battle Bingo

## Board generation
- Draw 24 objectives from the pool for the chosen class/variant (no duplicates), plus the centre square
- Balance: target roughly 8 easy (incl. centre), 8 medium, 6 hard, 2 very hard, 1 "good luck"
- **Every row, column and diagonal has at least two easy/medium squares and at most one very hard/"good luck" square**, so a line is realistic in 10 battles
- Random Ship Bingo: about 6 class-locked squares spread across classes and lines
- Seeded and reproducible (store the seed with the game)

## Audience (all optional, all with fallbacks; see `08`)
- **Chat adds a square**: before the game, chat nominates/votes on one objective from the pool to swap in; nobody votes → random
- **Bonus square ×2**: chat picks one hard square to be worth double; nobody votes → random
- **Sabotage**: once per battle, chat (or the random fallback) applies one handicap from the deck for that battle

## Display
- `/intermission`: the board is the mode's panel (`PANELS.bingo` in `live/web/intermission.html`), one of the two flat panels over the port. The info panel (game, battle count, next ship, score) is shared with free play (Jack, 9 Dec). The board sets its own size; Jack moves it in `/preview` (`layout.intermission.panel`). It shows the full board exactly in the approved style (`reference/bingo-card.html`), with ticked squares stamped (e.g. a bold black check or diagonal stamp; propose two options to Jack), score, battles used, lines completed highlighted
- `/overlay` widget: mini 5×5 (colour only, ticked squares filled black), score, "battle 4/10", "1 away from a line" hint
- End screen: final board, score breakdown, best moments

## Acceptance (Jack's MVP criteria, plus variants)
- Random 5×5 from a configurable pool with difficulty; no duplicates; balanced lines
- Manual completion from the dashboard (and hotkey); scores update automatically; rows, columns and diagonals detected; bonuses applied
- 10-battle game can be started, persists between battles and across a restart, and can be reset
- Board shows in OBS via the shared sources; readable at stream resolution
- Works with no audience at all
- Class cards and Random Ship Bingo (selector spin before each battle, class locks enforced) both playable
