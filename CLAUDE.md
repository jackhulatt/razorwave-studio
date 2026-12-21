# razorwave-studio

Tools for Jack's Razorwave channel (World of Warships streams and videos): YouTube analytics pipeline, Wargaming API module, chaos engine, ship selector, shared stream UI.

## Studio website

Read [Studio roadmap](docs/STUDIO-ROADMAP.md) and the top of [build status](docs/build/STATUS.md)
before Studio or Live analytics work. Update the roadmap checklist and handover together
when work changes. Record what was tested, what was deployed and the next action.
Studio M0–M10 are separate from the original Live build milestones.

For the Studio website and analytics migration, start with [Windows handover](docs/WINDOWS-HANDOFF.md)
and [Studio setup](docs/STUDIO.md). Keep the Windows-only Live app separate.

## Current build
The plan for the next build (one stream app with Bingo, The Gauntlet, Chat vs Me, preview mode and chat bingo) is in **`docs/build/`**. Start with `docs/build/README.md`, then `00-context.md` and `01-current-code.md`, before writing any code. Keep `docs/build/STATUS.md` up to date.

## Rules
- Python 3.11+, uv, pytest, ruff. Run `uv run pytest` and `uv run ruff check .` before every commit
- One branch per milestone; merge to `main` only after Jack has tested on Windows
- Never commit secrets (`.env`, `secrets/`) or `data/`
- Chaos effects only restrict Jack's own input/screen: never inject input, read game memory or automate play
- Every stream feature must work with zero chatters; no prizes decided by chance; low-key tone, no naval branding
- British English for anything viewers see
