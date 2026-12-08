# 10: Open questions for Jack

Ask before the milestone that needs the answer. Record the answer and date here. Proposed defaults in brackets.

## Before M1
1. **Package/app name** [`live`, launcher `start_live.bat`; any plain name Jack prefers]
2. **Does the in-battle HUD (chaos effects, reels) move to the flat printed-card style**, or keep synthwave while mode screens use the flat style? [Build mode UI flat with shared tokens; decide on the HUD after seeing both in preview]
3. **Where does the in-battle mode widget sit?** [Right side, under the enemy team list; verify against a 1440p battle screenshot]
4. **Hotkeys** for start battle / end battle / tick square [propose free Ctrl+Alt combinations that don't clash with F5–F12 already in use]
5. **Screenshots for preview mode**: Jack to supply a few 1440p battle and port screenshots

## Before M2 (Bingo)
6. **Paper test results**: which squares were fun, forgotten, too easy, impossible; is 10 battles right; was switching ships fun? (Jack is testing the cards in `reference/`)
7. **Ticked-square style** on the board (bold black check vs diagonal stamp vs fill)
8. **Random Ship Bingo ship pool** [selector preset "any"; allow choosing a preset at game setup]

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
- One program running as admin: **yes** (Jack, 8 Dec)
- Modes to build: Bingo, The Gauntlet, Chat vs Me; drop the random mission generator and "chat gives orders" modes (Jack, 8 Dec)
- Naming: low-key, no naval theming; "Chat vs Me" instead of "Chat vs Captain" (Jack, 8 Dec)
- Visual style for mode boards: flat printed-card style in `reference/` (Jack, 8 Dec)
- Bingo should be class-specific and work with the ship selector (Random Ship Bingo) (Jack, 8 Dec)
- Chat bingo for viewers, hosted on the VPS (Jack, 8 Dec)
