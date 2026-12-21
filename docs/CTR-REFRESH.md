# Monthly CTR refresh

**Existing Studio VPS** · The old helper instructions below assume a different
deployment. Follow [current operations](DEPLOY.md#existing-studio-server).
For a lifetime import, select public long uploads excluding manual Shorts, verify
the export period and units, back up the closed database, import only validated
figures via the pipeline outside collection, then republish and check Status.
Daily Reporting files and short experiment windows cannot replace lifetime figures.
Keep missing values unknown. Do not use the historical upload shortcut on this VPS.

The YouTube Analytics API won't serve thumbnail impressions or CTR for this channel, so they come
from YouTube Studio through vidIQ's browser extension, about once a month. It costs about
**5 vidIQ credits per 50 videos**: one call while the channel has 50 or fewer public long-form
videos.

When: the first weekend of each month, and about 2 weeks after any upload whose packaging
(title or thumbnail) you want to judge.

## Steps

1. **List the videos.** On the PC:

   ```powershell
   .\scripts\vps.ps1 reach-ids
   ```

   This prints the public long-form video IDs in batches of 50, plus the first upload date.

2. **Pull the report through vidIQ.** Have Chrome open, signed in to the channel's Google
   account, with the vidIQ extension connected. In the Razorwave project in Claude, ask:

   > Run the monthly CTR refresh: thumbnail_ctr for these video IDs from STARTDATE to tomorrow,
   > and save the result as data/reach_YYYY-MM-DD.json in the shape import-reach takes.

   and paste the output of step 1. Claude calls `vidiq_channel_analytics_extended` with
   `report: thumbnail_ctr` once per batch, with `startDate` set to the first upload date and
   `endDate` set to tomorrow (the end date is exclusive), so the figures are lifetime ones.
   Save the file into your local `data\` folder.

3. **Load it on the VPS.**

   ```powershell
   .\scripts\vps.ps1 import-reach data\reach_YYYY-MM-DD.json
   ```

4. **Check it.** In the dashboard's Formats tab, the caption under the table should show
   today's import date. `.\scripts\vps.ps1 status` shows it too.

## File format

`import-reach` takes a JSON list, or an object with the list under `"videos"`. Each item has a
video ID and both numbers, using either set of names:

```json
{"videos": [
  {"videoId": "abc123def45", "thumbnailImpressions": 2140, "thumbnailCtrPercentage": 6.1},
  {"video_id": "xyz987uvw65", "impressions": 880, "ctr": 4.3}
]}
```

CTR is a percentage (6.1 means 6.1%). Leave a video out rather than writing a 0 when vidIQ
returns no value for it: zero would count as a real 0% CTR.

## Things to know

- Each import **replaces** the previous figures for those videos. The table keeps only the latest
  lifetime figures, with the date they were loaded (`video_reach.imported_at`). Keep the JSON files
  in `data\` if you want the history.
- Lifetime CTR changes slowly once a video is a few weeks old. For a fair packaging test between
  two videos, compare them at the same age: run the report with a date range covering each
  video's first 28 days.
- Shorts are left out: their reach is the Shorts feed (stayed-to-watch), not thumbnail CTR.
