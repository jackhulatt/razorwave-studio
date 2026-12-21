# Razorwave Studio preview

Run from the repository root with `uv run python -m dashboard.studio --demo`.
Open [Home](http://127.0.0.1:8510). Reload the page after refreshing either data source.

- **Home** marks uploads (▲) and streams (◆) on the Channel pulse chart. **Early pace** lists uploads under 28 days old with watch hours so far against the median of at least three comparable uploads (same game, format and type) over the same number of days: Ahead at 1.5× or more, Behind at 0.6× or less. It needs every day reported, so it appears from the third day.
- **Planner** reads the Notion snapshot. Open a project to read notes or update its title and status after connecting. Published uses the checkbox even for archived projects. Calendar lists dated records.
- **Analytics** shows the Streamlit analytics app (`dashboard/app.py`) in a frame that fills the page, with its own page bar: Formats, Peers, Retention, Reach, Engagement, Upload timing, Playback, Search, Ships, Monetisation and All videos. Ships compares Jack's ship videos with other creators' from the content research and needs that collector to have run. The filters at the top apply to every page. Studio and Streamlit share the same login on the server ([setup](DEPLOY.md#analytics-inside-studio)). Search needs a collected Analytics window. The demo database has no search terms.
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

Use **Catalogue** to set formats and production hours for every public video in one table, or
open a video in the Library and expand **Format and production time**. Catalogue saves each change
as you make it. Its tabs are To review (uploads still labelled Other, or with a suggestion), All and
Set by hand. When you set a format by hand, Studio suggests the same format for unreviewed videos of
the same type whose titles share at least a third of their words with it (Shorts excluded). It shows
which title the suggestion came from; select **Use** or **Use all** to accept. Suggestions are never
applied on their own. For a lasting rule across future uploads, add a pattern to
`analytics/classify.py` and run `python -m analytics reclassify`. To correct the automatic
label or enter production hours from the Library, open the video. Saving recalculates Studio comparisons and ideas. Select
Automatic to undo the correction. Clear the hours to exclude an upload from effort analysis.
The server stores these choices in `formats.json` or `formats-demo.json` inside the private data
directory. They survive catalogue refreshes. The original database and Notion records are
unchanged.

The analytics pages read the same file, so a corrected format applies on every page. On the
server the dashboard mounts Studio's state read-only and finds the file through
`RW_STUDIO_FORMATS`. Locally both apps read `formats.json` from `RW_DATA_DIR`.

- **Formats** breaks uploads down by format, game, video type, length, year or game and format,
  on engaged views, views or watch hours in the first 28 days (choose under Filters).
- **Peers** compares each upload's 28-day watch hours with the median of other uploads of the
  same game, format and type (at least three with complete launch data). 1.5× or more is ahead,
  0.6× or less is behind, the same rules as Opportunities. It also shows watch hours per
  production hour and the share still watching at 30 seconds against the same peers.

A 28-day figure covers the publication date plus the next 27 days. Videos with a missing day are
left out of launch comparisons.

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
