# Chaos engine: stream start-up

## Before going live
1. **Streamer.bot**: open it. The WebSocket server (127.0.0.1:8080, auth on) and the Twitch/YouTube bot accounts must be connected.
2. **WoWS**: borderless windowed mode.
3. **Start the engine:** double-click **`start_chaos.bat`** in the repo folder and accept the admin prompt. A desktop shortcut works too (right-click → Send to → Desktop).
   - It runs `uv run python -m chaos run` as administrator.
   - Options pass through, for example `start_chaos.bat --dry-run`.
   - Leave the console window open: it narrates rolls, votes and chat posts.
4. **Control panel**: open http://localhost:8765/control. Check that chat says **connected** and dry run is **off**.
5. **OBS**: right-click both browser sources and choose **Refresh**:
   - HUD: `http://localhost:8765/`
   - Masks: `http://localhost:8765/masks`

   Both should be set to canvas size (2560×1440).
6. Press **Start** (or Ctrl+Alt+F7). The app opens in READY, and nothing rolls until you press Start.

## Hotkeys
| | |
|---|---|
| **Ctrl+Alt+F12** | **Kill switch**: clears everything instantly and turns chaos off (KILLED: nothing rolls and the chaos overlay hides) until you press Start |
| Ctrl+Alt+F7 | Start / pause / resume |
| Ctrl+Alt+F9 | Roll now (opens a vote in chat mode) |
| Ctrl+Alt+F8 | Random mode ↔ chat mode |
| Ctrl+Alt+F10 | Random timer on/off |
| Ctrl+Alt+F11 | Dry run on/off |

## Good to know
- **Chat posts** go out for timer rolls, hotkey rolls and votes. Effects fired from the control page are never posted.
- **Votes:** chat types 1, 2 or 3. With fewer than 3 voters the pick is random.
- **Timings:** presets (light, steady, chaotic) and per-effect timings are in the control panel. They save to `data/chaos/settings.json`.
- **Sound:** theme (synth) and volume are on the control panel. They play through the OBS browser source.
- **After pulling new code:** restart the app, then refresh the control panel and both OBS sources.
- **Recalibrate** if your resolution or HUD changes:
  ```powershell
  uv run python -m chaos calibrate minimap
  ```
  This works for crosshair, scoreboard and hud too.
- **Something wrong?** Check the newest file in `data/chaos/logs/`. The console also prints errors, for example `chat post error: ...`.
- **Stopping:** close the console window. Keys are always released, even if it crashes.
