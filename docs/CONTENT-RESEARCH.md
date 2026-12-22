# Studio Research

Open **Research → Creators** to review the tracked list. Potato Quality, Hagostaeldmann,
Trenlass, UrAvgWarGamer and Teamkrado were each identified by two sampled videos on
22 December 2026. Potato Quality and PQ LIVE have separate identities.
Use **Manage tracked creators** to save up to twelve YouTube channel IDs or
@handles, one per line. Prefer stable channel IDs. An empty saved list pauses
creator checks. Removing a creator leaves earlier observations in the database.
Demo edits and leads stay separate from production.

## What the evidence means

- **Creators** checks the latest 50 uploads per channel and keeps public videos
  longer than three minutes without live streaming details. This can include other
  games. Subject is the first title match against the Wargaming catalogue. The
  median publishing gap uses this filtered sample. Old ship-search results are
  grouped by display name for orientation and excluded from creator baselines.
- Compare cumulative views against the same creator's other uploads at similar
  ages. Use at most one observation per other video, choosing the closest age in
  the last 90 days of snapshots. The tolerance is 20% of age in whole days,
  floored to one day and capped at 14. Require at least three peers and a full
  calendar day of age. The multiplier needs a positive median. A dash means the
  comparison or prior observation is missing. Age uses UTC calendar dates.
- **Ships** links to the existing Analytics Ships report. The collector refreshes
  the 45-ship pilot using two relevance searches per ship, general and guide.
  English is a preference. Titles must name the ship, with WoWS context in the
  title or description. The title filter excludes Legends, Blitz and mobile.
  Only the general sample contributes to median views. Extra guide results count
  towards competition. Guide, review, build and similar title words are heuristics.
- **Gaps** requires five usable general counts across three creator names for
  uploads within 365 days of the check. Both searches must have succeeded on the
  same date within seven days. Priority divides median views by one plus the guide
  count. The list includes ships with no matching long public channel upload or
  coverage at least 365 days old. Check the linked sources, title matches, ship
  changes and available footage. Priority is for editorial review. It cannot
  predict views. Competitor watch hours, retention, CTR and impressions are unknown.
- **Trends** compares the same videos between observations. The ship median needs
  three general matches. Different intervals and exposure times make comparisons
  approximate. Newer videos can gain views without demand rising.
- **Queries** shows separate 30, 90 and 365 day ranked windows ending on the latest
  Sunday at least three days ago. Only the 90-day window contributes to ship cards.
  Never sum overlapping windows. These are searches already bringing views to this
  channel. A missing query can fall below the reporting cutoff.
- **Saved leads** keeps dated evidence and up to three example video links with
  optional game changes, footage, viewer requests and a next step. Cards also
  surface matching Ship notes and Live community markers when available. Add
  context manually. The collector does not read raw chat or infer patch changes.
  Leads use the Studio Journal and are visible to Studio users.

## Operations

The hosted Compose overlay sets `RW_RESEARCH=1` for Studio and the scheduler.
At 03:00 UTC, the scheduler checks creators, refreshes up to ten due ships oldest
first and fills missing query windows. Manual Status refreshes skip research.
The pipeline owns DuckDB writes and publishes the same copy used by Analytics.
The shared `requests/creators.json` file contains only a validated public list.
The default list applies when the file is absent. Preserve it during migrations.

The collector reserves each attempted public request before sending it. Local
limits per Pacific day are 20 search calls and 60 other Data API calls. A normal
five-channel run costs up to 15 creator calls plus at most 20 general/guide
search calls and 20 video detail calls. The separate Analytics API uses up to
six calls for missing query windows. [YouTube quota documentation](https://developers.google.com/youtube/data/determine_quota_cost)
describes the project-wide limits. Studio shows the collector's ledger only.
Check the Google Cloud console for actual project usage and remaining allowance.

Look at Studio Status and the latest Research run together. A failed creator lookup
shows its error type and last successful date. Failed ship requests keep the
previous sample. Each complete pair replaces only its ship in `research_videos`
and appends dated observations to `research_history`. Existing samples are copied
to history before replacement. The first run cannot establish creator growth.
Keep earlier handovers and both pending live-stream checks when updating status.
