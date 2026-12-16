# Search intelligence · 14 December 2026

## Milestone plan

1. Verify the APIs, compare matching private Studio windows, preserve the scheduler from
   origin/brief-06-analytics-upkeep (dafb953) on a branch from main. Its Docker setup uses
   uv.lock, a daily job, a consistent copy and a read-only Streamlit volume. Local DuckDB
   also serves stream tools. Use a separate RW_DATA_DIR for trials. The documented rw-vps
   alias was unavailable, so the actual deployed revision is unknown.
2. Collect bounded historical and recent source totals and ranked detail. Add optional
   bulk ingestion and isolated Studio snapshots. Validate revision replacement.
3. Add scoped filters, coverage, query language, ship aliases, age and exposure comparisons.
4. Record experiments and dated manual outcomes independently of traffic correlations.
5. Produce deterministic weekly Markdown, validate on synthetic data, then compare
   real bulk coverage when enabled. No production rollout or content changes here.

## Capability matrix

Automation describes API capability. Availability depends on the authorised channel.

| Question | Automation | Evidence and limits |
|---|---|---|
| Search volume and minutes | Full for reported totals | [Channel reports](https://developers.google.com/youtube/analytics/channel_reports) support insightTrafficSourceType, optional video filter and day. Limit of 50,000 video-days for source breakdowns. |
| Search phrases, channel or video | Partial | insightTrafficSourceDetail with insightTrafficSourceType==YT_SEARCH, optional video==ID, sort -views and maxResults up to 25. Views, engagedViews and estimatedMinutesWatched only. [Query](https://developers.google.com/youtube/analytics/reference/reports/query) has general one-based startIndex, but a live test at 26 failed. No assumption of further pages. Request historical windows subject to availability. |
| Daily terms per video | Partial | [Bulk channel_traffic_source_a3](https://developers.google.com/youtube/reporting/v1/reports/channel_reports) includes video, date, country, subscription and live splits, minutes, views, engaged views, duration and percentage. [Type 5](https://developers.google.com/youtube/reporting/v1/reports/dimensions) carries search text in traffic_source_detail. No documented top-25 cap. Potentially broader over time, unverified until matched downloads. |
| Browse, suggested, external | Partial | Bulk 3, 7 and 9 respectively. Suggested detail can identify a referring video and external detail a page. Analytics YT_RELATED and EXT_URL support ranked detail. Browse is an aggregate. |
| Thumbnail impressions and CTR | Partial | [Reporting reach](https://developers.google.com/youtube/reporting/revision_history) channel_reach_basic_a1 by video or channel_reach_combined_a1 with source, detail and device. No thumbnail metrics in Analytics channel traffic detail. Use Studio for older periods or absent splits. Never infer clicks from views. |
| Retention and engagement | Full for supported measures | Existing video_daily, engaged views and single-video elapsedVideoTimeRatio curves with audienceWatchRatio and relativeRetentionPerformance. No term-specific curve. Minutes per view is a proxy, especially for Shorts. |
| New vs returning viewers | Studio | No corresponding split in either channel report catalogue. Subscribed status measures something else. |
| Native title and thumbnail tests | Manual | No documented variant results endpoint in either catalogue. Record [Studio outcomes](https://support.google.com/youtube/answer/16391400?hl=en) including watch time share and inconclusive tests. |
| Complete long tail or market demand | Unavailable | [Thresholds](https://developers.google.com/youtube/analytics/data_model) are unpublished and variable. Low-volume terms and URLs may be hidden even in Studio. Missing detail cannot identify a specific suppressed term. |

[Reporting lifecycle](https://developers.google.com/youtube/reporting/v1/reports/) uses daily
Pacific files, first delivery within 48 hours, preceding 30 days generated for new jobs.
Historical files expire 30 days after generation, regular ones after 60. Follow page tokens
and prefer the newest creation for a period. Empty files can be valid. Analytics can end
early at the last available common metric date. Check project quotas for each API in
Google Cloud before increasing concurrency. No universal per-channel allowance assumed.
The existing youtube.readonly and yt-analytics.readonly OAuth scopes suffice for reads.
The initial SERVICE_DISABLED response was resolved on 14 December 2026. The two channel
jobs are active. Neither service activation nor creation of a remote job is implicit
in daily collection.

## Running locally

Use a separate data directory containing a catalogue and daily history, for example a
consistent copy from [the VPS helper](DEPLOY.md). A fresh directory needs the usual
`uv run python -m analytics backfill` first. Never copy a live database mid-write.

```powershell
$env:RW_DATA_DIR = 'data/trial'
uv run python -m analytics.strategy collect --budget 48
uv run python -m analytics.strategy weekly
uv run streamlit run dashboard/app.py
```

The existing `analytics schedule` process now runs these after daily refresh and before
copy-db. An isolated `analytics daily` still only refreshes the existing pipeline.
Allow two Analytics queries per window plus retries. Each run prioritises complete
Monday–Sunday windows ending at least three days ago, revisits recent weeks after five
days and reserves roughly half the budget for older gaps back to first publication.
Backfill can take months on large catalogues. Adjust the manual budget within project quota.
Check pipeline_runs for search and bulk errors. Scheduled weekly Markdown is refreshed
daily at `$RW_DATA_DIR/reports/weekly-YYYY-MM-DD.md` for the latest eligible Sunday.
The report uses Analytics weeks, daily metrics and the existing reach snapshot. Bulk is
shown separately. If using a server, the database copy excludes Markdown files.
Run weekly locally on the pulled copy to regenerate them.

The Search tab separates channel and video scopes and only combines aligned weeks or
bulk days. Empty responses are recorded in search_windows. A missing source or term
is unknown, including possible suppression. An explicit zero stays zero. No threshold
is inferred. Metadata comes from the current catalogue. Ship matching uses the first
recognised name, optional wg_ships and curated spellings. Series follows classify.py.
Inspect original rows for ambiguous matches. Age comparisons require full reported days.
The 50-view movement filter and five-peer packaging medians are editorial heuristics.
CTR, percentage viewed and reach can have different reference periods.

### Optional inputs

```powershell
uv run python -m analytics.strategy studio 'data/search.zip' 2025-01-01 2025-12-31 --video VIDEO_ID
uv run python -m analytics.strategy experiments data/experiments.json
uv run python -m analytics.strategy bulk
```

Use English, search-filtered Studio Table data.csv or ZIP. Supply inclusive dates and
the exact video ID. Omit --video only for channel exports. Same scope and dates replace
the previous snapshot. Differently dated snapshots are selected individually.

For title, description or thumbnail tests, maintain an ignored JSON list. Give each
experiment a distinct name. Append a dated entry for each change. Same-day edits replace
the earlier entry. Include Studio shares, test dates, sample and uncertainty in result.

```json
[{"name":"Example video · thumbnail","recorded":"2026-01-01","status":"planned",
  "variants":["Close crop","Wide crop"],"result":null}]
```

Bulk requires the Reporting API enabled and existing channel_traffic_source_a3 and/or
channel_reach_combined_a1 jobs for this account. The command only lists and downloads.
Set RW_BULK=1 to include it in the scheduler once configured. All available pages are
checked for new revisions. Rows retain raw metrics with country/device splits pooled
only for additive dashboard totals. Never sum rates. Confirm CTR units before comparison.
The bulk command reports missing jobs, pending delivery or the latest available date and
number of imported files per type. Re-run weekly after importing. The Search tab and
Markdown compare distinct original labels and disclosed views for matching channel weeks.
Incomplete traffic weeks have blank bulk metrics. Reach files are counted separately.
Compare Studio only for the same dates and scope. Both jobs delivered 30 files through
13 December in the isolated trial. Raw CTR units still need independent validation.
Existing [reach imports](CTR-REFRESH.md) still
feed packaging comparisons. Keep exports, reports and experiment results under data/.

## Playback location

`uv run python -m analytics daily` and `backfill` include the
[Analytics playback location report](https://developers.google.com/youtube/analytics/channel_reports).
No Reporting job or additional scope is needed. Each video adds one query per run.
The first run requests history from the Pacific date of publication. Daily runs
revisit the refresh window and catch up from the last reported day. Each returned
day replaces its location split atomically. Empty responses preserve previous data.
`status` shows coverage and `export` includes `video_playback_daily`.

In the Playback tab choose a video and Pacific calendar dates. The sidebar filters
publication dates and privacy. The weekly Markdown report includes public long-form
videos with data in the selected week. Missing rows are unknown. A first calendar
day can cover only a few hours. Compare similar windows, formats and counting rules.

The [location codes](https://developers.google.com/youtube/analytics/dimensions#insightPlaybackLocationType)
describe where playback occurred. A Browse recommendation can lead to a WATCH play.
BROWSE includes playback in Home and subscription feeds. Neither proves viewer intent.
Engaged percentage divides summed engaged views by summed views. Watch share divides
location minutes by the video's reported minutes across all locations. Zero denominators
are blank. The API omits average duration here, so use Studio for that measure.
