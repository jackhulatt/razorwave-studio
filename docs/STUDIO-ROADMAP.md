# Razorwave Studio roadmap

Agreed 21 December 2026. **Current milestone · Studio M5**. M1 and M2 await the next live stream.
M3 awaits scheduled research snapshots. All of M1 to M5 is on `main` since 29 December, merged at
Jack's request with their Windows checks still open below. Start with the
[latest handover](build/STATUS.md) for the branch, deployment, checks and next task.
These numbers belong to Studio and Live analytics. The original [Live build](build/README.md)
uses its own numbering.

## Working agreement for Claude Code and Codex

- Read [project guidance](../CLAUDE.md), [Windows handover](WINDOWS-HANDOFF.md)
  and [existing server operations](DEPLOY.md#existing-studio-server). Check the current
  branch, worktrees and local changes before editing. Preserve work in progress.
- Keep this file as the shared plan. Tick only verified outcomes. Record partial work,
  evidence, unresolved decisions and the next concrete action at the top of
  [build status](build/STATUS.md) before handing over. Keep earlier entries as history.
  Distinguish local tests, deployed revision and Jack's sign-off. Update both files
  when progress changes. Use one branch per milestone. Jack tests on Windows before merge.
- Keep Live usable offline and with zero chatters. Studio receives events only.
  OBS, microphones, input and game controls stay on Windows. Preserve channel history.
  Keep private data, tokens, databases and Notion snapshots outside Git.

## Delivery order

| Stage | Priority | Effort | Outcome |
| --- | --- | --- | --- |
| M0 | P0 | Medium | Reproducible release and verified data |
| M1 | P0 | Medium | Durable Live sessions and background sync |
| M1.1 | P0 | Medium | Follow OBS streaming and recover interrupted sessions |
| M1.2 | P0 | Medium | Identify broadcasts and sample YouTube and Twitch audiences |
| M2 | P1 | Medium | One-click markers and creator observations |
| M3 | P1 | Medium | Competitor and ship research |
| M4 | P1 | Medium | Home for daily decisions |
| M5 | P1 | Large | Evidence-backed observations |
| M6 | P1 | Medium | Optional DeepSeek analysis via OpenRouter |
| M7 | P2 | Large | Stream timelines and post-stream reviews |
| M8 | P2 | Medium | Production history and experiments |
| M9 | P2 | Large | Questions, weekly reviews and content briefs |
| M10 | P3 | Ongoing | Evaluate advanced analysis as evidence accumulates |

Capture time-sensitive Live events early. M3 and M4 can progress while stream history
accumulates. Prototype M6 with synthetic evidence alongside M5. M7 needs M1–M2.
M9 combines M3, M5–M8. Keep the existing Streamlit reports accessible throughout.

## M0 · Production readiness

### M0.1 · Releases

- [x] Map the analytics stack, other worktrees, outstanding files and deployed source.
  See the [M0 release inventory](build/STATUS.md#m0-release-inventory).
- [x] Review the research collector for integration in M3. Assess tier chapters
  separately. Reconcile ownership of outstanding work without discarding local files.
- [x] Show the running revision in Studio. Document repeatable export, verification,
  rollback and a recovery drill. Preserve server-only overrides and credentials.
- [x] Record Jack's Windows acceptance and merge the reviewed release through `7a6c8e4`.
- [x] Jack accepted the deployed `cc6994a` web changes on Windows on 22 December (Taipei).

### M0.2 · Operations

- [x] Check scheduler, copy publication, Studio, dashboard, Notion and Wargaming health.
- [x] Verify an early refresh, including cooldown and publishing. Confirm backup
  restoration on an isolated copy.
- [x] Verified the unattended 22 December 2026 03:00 UTC cycle. Daily, search,
  bulk and Wargaming completed and Studio received the copy at 03:00:48 UTC.
- [x] Audit search, reach, retention, playback and research freshness.
- [x] Resolve or explain coverage gaps and surface failed, incomplete and stale inputs
  before using them for recommendations.

### M0.3 · Acceptance and data quality

- [x] Exercise all eleven reports and Catalogue on isolated data, including empty
  Search and Ships states and stale Catalogue writes.
- [x] Expand incomplete-data checks and add browser regressions for navigation, edits and retry.
- [x] Check signed-in navigation and real report coverage. Verify a deliberate
  Catalogue edit and reset with Jack. Review classifications and missing hours.
- [x] Reconcile metric definitions, launch dates and sparse reporting across pages.

Exit when we can reproduce and restore the release, explain gaps and trust the
verified reports. A passing test suite alone leaves Windows acceptance open.

## M1 · Live analytics foundation

- [x] Give each broadcast a stable ID, UTC times, platform IDs, title, topic, preset
  and linked games, modes and battles. Separate preview sessions from broadcasts.
- [x] Journal timestamped gameplay, replay results, votes, activities, aggregate
  chat, breaks, scenes and editorial events locally. Check platform support for
  audience sampling and distinguish missing samples from zero viewers.
- [x] Upload in the background through a dedicated authenticated endpoint. Validate
  versioned events, deduplicate retries, expose sync status and let the pipeline
  own DuckDB writes.
- [x] Support provenance-labelled historical games in local staging. No historical
  uploads authorised. See [operator and recovery notes](LIVE-ANALYTICS.md).

- [ ] Windows exit test · disconnect mid-stream, restart Live, reconnect and verify
  one complete session in Studio with no duplicate events or disruption to gameplay.
  Automated recovery passed on the M1 build `658b070`. Await Jack's
  normal Windows run with a tracked broadcast before merging.

### M1.1 · Follow OBS

- [x] Observe streaming independently of recording and scene switching. Start once,
  recover after reconnect or Live restart, and allow late results before finishing.
- [x] Show stream health, duration, running totals, break scene and manual fallback.
- [ ] Verify a normal Windows broadcast, recording-only run and temporary disconnect.

### M1.2 · Platform metadata and audiences

- [x] Match active YouTube and Twitch streams, capture titles and IDs, sample viewers
  independently, and retain manual entry when credentials or counts are unavailable.
- [x] Show latest and peak samples per platform and publish metadata to Streams.
- [ ] Validate each platform with a real broadcast. Keep missing counts distinct from zero.

Deployed 22 December. Follow OBS, platform checks and sync are enabled on Jack's
PC for the next normal launch. YouTube discovery authenticated with no active stream.
Twitch authentication, channel lookup and Live's stream lookup passed while
offline. See [setup and acceptance](LIVE-ANALYTICS.md).

### Live screens (outside the Studio milestones)

- [x] Countdown, Starting soon, Be right back and Stream ending in Live, run from the dashboard's Screens tab.
- [x] Jack confirmed they work in his OBS on 26 December.
- [ ] Use them on a real broadcast.
- [x] Chat commands in Live. Jack confirmed `!ship` and `!discord` work in his real chats on 26 December.
- [x] `!prime`, `!lurk`, `!build` and a Prime reminder built on 28 December.
- [x] `!build` in Warships too, and the 1.1.0 game mod installed for Tanks (28 December).
- [ ] Try `!build` in both games.
- [ ] Use the chat commands on a real broadcast.
- [ ] Donate link in YouTube and Twitch chat every hour while people are chatting, in changing words: built and tested locally, not yet seen in real chat.
- [ ] Thanks in chat and on stream for Ko-fi tips and Twitch subs: Jack's Ko-fi test tip worked on 27 December. Still to see: a real tip and a real Twitch sub.
- [ ] Alerts on stream for follows, subs, bits, raids, YouTube members and prediction winners: built 27 December. Still to see: OBS and a real broadcast.
- [ ] An alerts queue on the dashboard: see who's waiting, reorder, hide a message, pause, and show one again. Built and checked in the browser on 29 December. Still to do: Jack tries it on a stream.
- [ ] Read alert messages out on stream (TTS): built on 29 December on `codex/read-aloud` with Kokoro's George (`docs/build/15-read-aloud.md`). Next: Jack tries it in OBS, then a real stream.
- [ ] The alerts' new look, with a sky for each event, and Ko-fi tips as our own alert: built and checked in the browser on 29 December. Still to do: Jack tests it in OBS, sends a Ko-fi test tip and turns off Ko-fi's own alert box.
- [ ] A new look for the port and battle overlays to match the alerts: planned with Jack on 29 December (`docs/build/16-overlay-look.md`). All 8 steps are built and on `main`: the port, the garage, the new cards between battles, the battle widget, chat and predictions, chaos, with alerts waiting for a vote or roll, and eight skies through the stream. Jack has streamed with it and loves it, so it's the default. The Warships badges are built too. Still to see: the skies and the glide in OBS, and a badge arriving after a real Warships battle.
- [ ] Votes in both chats from the Live tab: built and tested locally on 27 December. Still to see: real chats and a real broadcast.
- [ ] Bottom bar shows a second handle until the first battle ends: built and checked in the browser on 27 December. Still to see: OBS.
- [ ] Banned, timed-out and deleted messages come off the stream's chat: built and tested locally on 27 December. Still to see: a real ban on Twitch, and a deleted message on YouTube.
- [ ] Win or loss and damage predictions in Live: used on the broadcast of 27 December, when one YouTube bet was paid out and Twitch got stuck after three. One-word bets, 3 minutes, an on-screen card and the Twitch fix built 28 December. Still to do: Jack's changes in Streamer.bot, then a real broadcast.
- [ ] Warships results save themselves, also for battles left early: built 28 December and tested with the battles of the 27th. Still to see: a real battle.
- [ ] Battle chat keeps each message for 2 minutes: built 28 December. Still to see: OBS.

## M2 · Live markers and creator journal

Deployed `8eaceff` to Studio and pipeline on 22 December. Marker sync is enabled.
The Windows and live platform checks below and in M1 remain open.

- [x] Add operator-only buttons and optional configurable hotkeys for highlight,
  funny moment, great battle, idea, community insight, technical issue and note.
  One click, no mandatory typing. Allow 30, 60 or 120 seconds backdating.
- [x] Link stream and recording offsets to the relevant battle, ship, tier, class,
  map and mode. Check markers never appear on viewer overlays.
- [x] Offer an optional debrief covering successes, problems, next changes, clips
  and enjoyment. Attach free-text notes or hypotheses to content, streams, battles,
  formats, ships, thumbnails, experiments, competitor videos and Planner records.
- [x] Automated exit test retrieved a 60-second backdated marker with its original
  battle, stream and recording offsets, saved result and later replay damage.
- [ ] Windows acceptance alongside M1. Confirm a real marker against the recording,
  use an optional shortcut and review the [Journal workflow](LIVE-ANALYTICS.md#private-markers-and-journal).

## M3 · Competitor and content research

See [Research setup, evidence and limits](CONTENT-RESEARCH.md). The daily list starts
with Potato Quality, Hagostaeldmann, Trenlass, UrAvgWarGamer and Teamkrado.

- [x] Integrate the reviewed collector and existing Ships report. Schedule public
  snapshots with quota, freshness and failure reporting. Manage tracked creators.
- [x] Compare similar-aged uploads to each creator's own baseline using public
  metrics. Track titles, subjects, dates, duration, cadence and growth.
- [x] Add Research views for creators, ships, trends, gaps, queries and saved leads.
  Connect coverage age, game changes, available footage, viewer requests and
  channel searches. Label inferred demand and unavailable competitor metrics.

- [x] Automated exit test traced a suggested subject to a dated sample, creator and
  video evidence and a single 90-day channel search window. Hosted evidence
  and remaining checks are in the [handover](build/STATUS.md).
- [ ] Verify publication after the first unattended run, then check growth after
  multiple observations. Jack to review Research on Windows before merge.

## M4 · Studio Home

- [x] Deploy Studio alone and verify Home on the VPS. Revision `797dfd7`
  served all three periods on 22 December. Analytics and the scheduler stayed up.
- [x] Show channel performance over 7, 28 and 90 days against equivalent periods,
  freshness, recent upload pace and the most important issues.
- [x] Link findings to reports, upcoming Notion projects, latest stream, content
  opportunities and experiment reviews. Add configurable sections and dismissal.
  Show useful empty states until each source is available. See [Home](STUDIO.md).
- [ ] Jack to try the two-minute review on Windows before merge.
- [ ] Add the optional Home briefing when M6 has validated evidence and cost controls.

Exit test · identify channel health, recent performance, urgent actions, next content,
last stream and open questions in a two-minute review.

## M5 · Automated insights

- [x] Deploy Studio `9ffde12` and reproduce both initial findings from the
  published comparison rows on 22 December. See [handover](build/STATUS.md).

- [x] Start with tested rules for packaging, retention, launch pace, evergreen growth,
  search, formats, production return and subscriber conversion. See [Insights](STUDIO.md#insights).
- [ ] Expand the initial 13 measures towards 25–30 useful observations including
  competitor and stream comparisons after repeated research and live samples.
- [x] Show evidence, comparison group, sample size, confidence, possible explanation,
  suggested action and review date. Handle sparse data, seasonality and confounders.
  Suppress repeats and distinguish association from causation.
- [x] Support useful, already aware, misleading, investigate, experiment, Planner
  draft and dismiss feedback. Refresh after successful collection.
- [ ] Jack to check findings and feedback on Windows. Recheck after first scheduled publication.

Exit test · reproduce each finding from linked figures and suppress unsupported claims.

## M6 · Optional AI via OpenRouter

- [ ] Evaluate Jack's exact DeepSeek model on synthetic and reviewed cases. Keep
  calculations in Python and DuckDB. Send selected evidence and validate structured
  outputs, numerical claims and evidence references before display.
- [ ] Keep credentials server-side. Configure model, provider privacy and retention,
  sharing, connection test, schedule, caching, usage and spending limits. The proposed
  US$5 monthly cap needs confirmation before paid use.
- [ ] Exclude raw chat, viewer identities, private documents and full databases.
  Require approval for Notion writes. Preserve deterministic views during outages.

Exit test · reject an invented number, enforce the budget and demonstrate offline fallback.

## M7 · Stream reviews

- [ ] Compare similar broadcasts on audience, chat, participation, downtime, battles,
  results, activities and subscriber gains. Show coverage and sampling gaps.
- [ ] Align the interactive timeline with battles, markers, notes, breaks and audience
  samples. Export editing markers, chapter drafts, clip candidates and footage links.

Exit test · find a recorded moment from a review and verify its editing timestamp.

## M8 · Experiments and content lifecycle

- [ ] Link research, Notion, Catalogue, stream footage and publication. Add series,
  ships, objectives, effort, topicality, thumbnail style, introductions and game updates.
- [ ] Extend the existing experiment journal with hypotheses, variants, measures,
  review dates and outcomes. Compare effort, subscriber return and reusable footage.

Exit test · follow one idea through publication, measurement and a documented decision.

## M9 · AI-assisted strategy

- [ ] Answer questions through controlled analytics queries with supporting links.
  Produce weekly reviews and draft briefs with audience, differentiation, structure,
  titles, thumbnail concepts, footage and previous lessons.
- [ ] Keep editorial approval with Jack. Explain uncertainty and missing evidence.

Exit test · reproduce the figures behind a recommendation and approve or reject its draft.

## M10 · Longer-term options

- [ ] Evaluate thumbnail vision, transcripts, clip detection, patch notes, seasonal
  planning, portfolio forecasts, scheduling, cross-platform comparisons, personalisation
  and long-term goals against measurable benefit, data availability and cost.

## Navigation direction

Group Home, Insights and Ask Studio under Overview. Group Planner, Catalogue,
Opportunities and Research under Content. Keep Analytics, Streams and Experiments
under Performance, Journal, Library and Handbook under Knowledge, and Status and
Settings under System. Introduce links as features ship.
