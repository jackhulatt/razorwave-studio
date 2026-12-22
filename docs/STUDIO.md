# Razorwave Studio preview

Open [Home](http://127.0.0.1:8510) for a local preview. Studio serves the website on
8510 and loads Analytics from a separate Streamlit process on 8501. The hosted site
already runs both services.

### Local preview with Analytics

From the repository root, use two PowerShell windows. For an isolated demo, choose a
fresh directory and set the same `RW_DATA_DIR` in both windows. Streamlit picks a
populated channel database first even when Studio has `--demo`. Only generate demo
data in a directory where it is safe to replace the synthetic database.

Start Streamlit in the first window.

```powershell
$env:RW_DATA_DIR = Join-Path $PWD "data\studio-preview"
uv run python -m analytics demo
uv run streamlit run dashboard/app.py --server.address=127.0.0.1 --server.port=8501 --server.baseUrlPath=analytics
```

Start Studio in the second window.

```powershell
$env:RW_DATA_DIR = Join-Path $PWD "data\studio-preview"
$env:RW_ANALYTICS_URL = "http://127.0.0.1:8501/analytics/"
uv run python -m dashboard.studio --demo
```

For channel data, point both processes at the same channel directory, skip demo generation
and omit `--demo`. **Connected Planner edits can change real Notion records even in demo mode.**

### Pages

Status shows the Studio image revision when supplied at build time. See the
[release checks](DEPLOY.md#updating-a-studio-web-release) for per-service verification.
Opportunities flags source checks needing attention before you act on a suggestion.
Catalogue counts known production hours and marks differences between the saved
Short format and the source type. This keeps deliberate overrides visible.

Lifetime CTR coverage includes public long uploads at least seven days old, excluding
manual Shorts. Status flags missing figures, unknown dates and stale imports even
when a newer import covers other videos. Streams remain in the retention check.
Daily Reporting impressions use Pacific dates and curves stop at the first missing
day. For video daily metrics, Formats, Timing, All videos, Search launch cohorts,
Engagement, Peers and Reach long tail use the stored UTC publication date. The
display timezone changes the weekday and slot in Timing. Long tail requires two
complete, non-overlapping 28-day windows. Its intervening history can have gaps.

- **Home** compares the latest reported 7, 28 or 90 days with the preceding equal period. Both windows need every day. Watch hours and views show percentage changes unless the baseline is zero. Net subscriber changes and changes from zero use counts. Select a total to open its report. Public release counts include Shorts under uploads. Channel pulse marks uploads (▲) and streams (◆).
- **Priorities** shows up to three source warnings and slow launches, with failed and missing sources first. Use × to dismiss an item until its source state, latest reading or launch age changes. **Customise** restores dismissals and changes visible sections in this browser. Status always shows the full checks.
- **Early pace** compares watch hours from day 3 through day 27 with at least three comparable uploads of the same game, format and type over the same number of days. Every day must be reported. Ahead starts at 1.5× the median and Behind is 0.6× or less.
- **Daily review** starts with the dated active projects, then the latest tracked broadcast among the last 100 sessions and its Journal link. Imported games are skipped. Check the top ranked idea or new pitch, creator coverage and guide gaps. Creator coverage counts tracked creators with any successful published check. Open Research for individual dates and failed attempts. Review the latest Journal hypothesis and expand the latest entry for each of the five most recently recorded experiments. Home reads local data without triggering collection or sending anything to an AI service.
- **Planner** reads the Notion snapshot. Open a project to read notes or update its title and status after connecting. Published uses the checkbox even for archived projects. Calendar lists dated records.
- **Analytics** opens Formats by default. The page bar also offers Peers, Retention, Reach,
  Engagement, Upload timing, Playback, Search, Ships, Monetisation and All videos.
  Shared filters persist between reports. Search has its own windows and scope, and
  Monetisation uses channel totals. Search needs collected queries, which the demo lacks.
  Ships compares Jack's videos with other creators' videos and requires the research collector.
  Studio and Streamlit [share the hosted login](DEPLOY.md#analytics-inside-studio).
- **Catalogue** lists public videos. [Review formats and hours](#formats-and-editorial-priorities)
  here to update Studio comparisons and Analytics.
- **Library** includes public videos and first-month comparisons. **Opportunities** uses the same rules as the offline briefing. Suggestions never write to Notion automatically.
- **Status** shows how current each source is: the database Studio reads, the latest daily, search, Reporting and research runs, the newest reported YouTube day, retention and reach coverage, ranked searches, the Wargaming snapshot and the Notion sync. Optional collectors appear once they have run. The sidebar summarises sources that need attention. Status also offers **Sync now** for Notion and, on the server, **Refresh YouTube data**, which asks the scheduler for an early refresh ([setup](DEPLOY.md#refresh-requests-from-studio)). Thresholds live in `dashboard/studio/health.py`.
- **Handbook** reads selected pages as text, headings, links, lists and tables. Open Notion for diagrams, embedded media or editing.

## Private Notion snapshot

### Connect on the Mac

1. In the [Notion developer portal](https://app.notion.com/developers/connections), switch to the
   Razorwave workspace. Under Developer connections select New connection, name it Razorwave Studio
   and choose API token. Creating an internal connection requires a workspace owner.
2. Enable Read content and Update content. Enable Insert content for saving suggestions.
   Leave user and comment access disabled.
   In Content access select the original Content database inside the planner's Master Databases.
   For handbook updates add Channel home and the separate ship review playbook. Access includes
   descendants. The same connection has update capability on every shared page, although the app
   only sends changes for editable planner records. Leave handbook pages unshared if preferred.
3. Copy the token from Configuration. In a local Terminal at the project root run
   `uv run python -m dashboard.studio.credential`. Paste at the hidden prompt and press Return.
   The command checks planner read access before saving the token as a local plain-text file
   at `~/.config/razorwave/studio-notion.token` with owner-only permissions on macOS.
   Clear the clipboard after use. Never put the token in chat, shell history, Git or the browser.
4. Run `uv run python -m dashboard.studio --demo` if the local server is stopped. Demo applies
   to analytics only. The Planner edits real Notion records. Check Planner for the last sync time.
   On a rejected edit, check Update content access or reopen the project after a fresh sync.

The server checks for credentials every 15 seconds, pulls on connection and refreshes every
five minutes while it is running. Sync now requests an earlier pull. Open pages check for
new snapshots every 15 seconds. Reload to see changes if a search or a dialogue is open.
Unavailable document bodies can use cached text. Failed pulls keep the previous file.
Revoke the token in Notion to disconnect. Local snapshots remain until removed.

The server validates the original data source and last edit timestamp before sending an explicit
title or status update. A concurrent edit between that check and the update can still conflict.
Rename replaces the plain title, including any previous inline styling. Scheduling and publishing
remain separate. Use Notion for freeform records, editing article bodies, dates, tags and published work.

[Internal connection setup](https://developers.notion.com/guides/connections-and-tokens/internal-connections)
· [Capabilities](https://developers.notion.com/reference/capabilities)

### Configuration and manual imports

The optional process variable `RW_NOTION_TOKEN` overrides the local token. Keep it out of shared
Compose environment files. The hosted service uses a separate read-only credential mount.

Place `studio-sources.json` under `RW_DATA_DIR` (default `data/`). A local configuration has
already been prepared on the development Mac. For other installations use the following shape.

```json
{
  "source": "<Notion data source UUID>",
  "planner": "https://app.notion.com/p/<planner page ID>",
  "docs": [{"title": "Writing standards", "url": "https://app.notion.com/p/<32-character page ID>"}]
}
```

Run `uv run python -m dashboard.studio.import_notion` to refresh. The importer reads Name,
Status, Topic, Type, Archive, Published, Link and Publication Date from the Razorwave planner.
It fetches notes on open projects. It replaces `studio-notion.json` after the import succeeds.
Keep both JSON files private. Each local user with access to the running site can read the snapshot.
Use the [data source query](https://developers.notion.com/reference/query-a-data-source)
and [page Markdown](https://developers.notion.com/reference/retrieve-page-markdown) references for API details.

## Deployment boundary

This preview binds to loopback and serves an explicit list of assets and local JSON endpoints.
The Python listener has no built-in login. Keep it private. The [hosted deployment](DEPLOY.md#existing-studio-server) packages the fonts and authenticates every route at Caddy.
Razorwave Live remains a standalone Windows application.

## Formats and editorial priorities

Search **Catalogue** by title, format or type. **All** includes every public video.
**To review** shows uploads and streams with no manual format that are labelled Other
or have a suggestion. **Set by hand** includes hours-only edits.

Each change saves separately. Wait for **Saved**. Select **Automatic** to remove a
format override and clear the hours to remove the production estimate. You can also
open **Format and production time** in Library. Reopen Catalogue to refresh the counts.

Suggestions use the closest manually labelled title of the same type, excluding Shorts.
After removing common words, the titles must share at least 34% of their combined
distinct words. Studio only proposes a change when the match differs from the automatic
format. Check the example title and select **Use** to accept one suggestion.

**Use all** counts and applies the suggestions visible in the current tab and search.
It saves one row at a time. On failure it stops and reports how many were saved.
Earlier saves stand. Check the affected row and retry the remaining suggestions.
If another edit changed the format or hours, reload to see the latest values first.

For a lasting rule across future uploads, add a pattern to `analytics/classify.py` and
run `python -m analytics reclassify`.
The server stores these choices in `formats.json` or `formats-demo.json` inside the private data
directory. They survive catalogue refreshes. The original database and Notion records are
unchanged.

The analytics pages read the same file, so a corrected format applies on every page. On the
server the dashboard mounts Studio's state read-only and finds the file through
`RW_STUDIO_FORMATS`. Locally both apps use `formats.json` for channel data and
`formats-demo.json` for demo data. Reopen Analytics to load changes.

- **Formats** breaks uploads down by format, game, video type, length, year or game and format,
  on engaged views, views or watch hours in the first 28 days (choose under Filters).
- **Peers** compares each upload's 28-day watch hours with the median of other uploads of the
  same game, format and type (at least three with complete launch data). 1.5× or more is ahead,
  0.6× or less is behind, the same rules as Opportunities. It also shows watch hours per
  production hour and the share still watching at 30 seconds against the same peers.

A 28-day window covers publication day and the next 27 days. Peers, Formats and Engagement require
all 28 days for each launch measure. A missing value excludes that measure even if
the other figures are complete. Engagement requires at least 200 views or engaged views
in the selected denominator. Choosing watch hours uses views for these rates.

[Opportunities](http://127.0.0.1:8510/#opportunities) uses the latest planner snapshot and the
public catalogue. Only unpublished, unarchived records with Idea status enter the ranking.
Studio infers the series and content type from the title and planner tags. Challenge and funny
ideas, uncertain classifications and groups with fewer than three complete launches appear
separately as experiments. This first model focuses on World of Warships.

- Format earns up to 50 points. Divide the series median launch watch hours by the WoWS median
  for the same content type and multiply by 25.
- Coverage adds 15 points when a recognisable subject has no match in public video titles.
- Search adds up to 35 points according to the subject's share of views across the latest
  ranked Analytics channel queries. Without queries, the maximum is 65. These figures measure
  searches that reached the channel. They cannot measure total YouTube demand.

Matching uses normalised title phrases and can miss aliases. Equal scores are ties. New ideas
surface uncovered searches and pair strong guides with an editorial prompt. Review and customise
a pitch with **Add to Notion**, then choose **Save to Notion** to create a Video with Idea status.
The title is checked against cached records and exact title matches in the live database.
Demo mode still creates real records but leaves the optional notes blank by default. Follow-ups and Video health use the separate 1.5× and
0.6× launch benchmarks. The demo combines real planner titles with synthetic analytics.

## Insights

Open **Insights** from the sidebar or Home. The inbox recalculates from the
published copy on entry, on Refresh and every five minutes while idle. Open
**Reproduce comparison** to check both sets of figures, dates and linked
uploads. Multiple values use their median. Thresholds use unrounded numbers.
Check Status for coverage. Updates, holidays, topic demand and traffic mix
can all affect comparisons. No seasonal adjustment or causal model is applied.

| Measure | Evidence required |
| --- | --- |
| Early pace | Days 3–27 against complete launches at the same age |
| Launch hours and production return | Complete first 28 days, positive recorded work hours for return |
| Packaging CTR | At least 1,000 impressions, imported within 35 days, publication dates within 60 days |
| Retention and depth | Lifetime curve near 30 seconds or first-month average percentage viewed, 500 launch views |
| Subscribers gained, likes, comments and shares | Per 1,000 first-month views, at least 500 views, complete counts, same side of the August 2026 counting change |
| Format | At least three complete launches against five other uploads in different formats for that game and type |
| Back catalogue | At least 90 days old, two complete 28-day periods with at least one watch hour each and five hours difference |
| Search | Same normalised query in consecutive ranked weeks, latest within 14 days, at least ten views in each and a gap of 20 |

Individual upload comparisons use the first 120 days of eligibility with
at least three other uploads of the same game, type and format from the
last 365 days. CTR differences need 1.5 percentage points, retention and
depth eight points. Other measures need at least 1.5× or at most 0.6×
a positive baseline. Confidence is a sample-size guide. Eight peers earn
Moderate, with five observations also required for formats. Otherwise it is
Limited. The suggested review interval is three days for pace and seven for
other findings.

**Investigate**, **Experiment** and **Planner draft** retain a dated copy in
Review. These are decisions to follow up. Only **Save to Notion** in the
draft editor creates a planner idea. Useful, Already aware, Misleading and
Dismiss move the finding out of the inbox. History shows the latest decision
and original figures. The same measure, subject and direction stay suppressed
until Restore clears that decision. Opposite movements can still surface.
Feedback lives in private Studio state in `insights.sqlite` or
`insights-demo.sqlite`. Preserve that volume independently of the analytics copy.
