# Live broadcasts in Studio

In normal Windows Live, open **Broadcast** and enable **Follow OBS streaming**
and **Check platforms every minute**. Settings persist on this PC. Open Live
before going live. Start and stop the stream in OBS as usual.

**All OBS streams count, including tests.** Uncheck Follow OBS before a test,
or run Live with `--dry-run` for an isolated preview. Turning off Follow OBS
during tracking leaves the current session open for manual finish.

The monitor reads [OBS stream status](https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md#getstreamstatus)
and the program scene every two seconds over a separate WebSocket connection.
It uses the OBS host, port and `OBS_WEBSOCKET_PASSWORD` already configured
for Live. Scene switching can stay off. Recording alone does not start tracking.
OBS duration estimates the start if Live joins late. Earlier gameplay cannot be
reconstructed. The dashboard shows skipped frames and congestion as reported by OBS.

Keep Live and OBS open until tracking finishes. Live waits for 30 seconds of
confirmed inactivity for replay results. A reconnect or unreachable OBS cancels
that countdown. If OBS stays unavailable, finish manually. One broadcast spans
games and survives Live restarts. If a new stream started more than 30 seconds
after the last saved OBS reading while Live was closed, Live closes the previous
session on recovery. The finish timestamp then reflects recovery time.

In **Automatic tracking settings**, optionally enter the exact OBS break scene
and a preset label. Entering that scene starts a break and leaving it ends a
scene-initiated break. Manual breaks remain under your control.

**Manual tracking** accepts a title and optional topic, preset and platform IDs.
Manually started sessions require manual finish. **Finish tracking** disables
Follow OBS to prevent an immediate restart. Re-enable it before your next stream.

## Audience and platform setup

Use **Start break** and **Finish break** to mark the interval. Capture continues
through breaks. Enter concurrent viewers only when known. Zero is a measurement.
Studio shows the largest recorded sample per platform and a dash when none exists.
Each platform checks independently during tracking. Lookups run in the background
and retry every minute. If the platform is unavailable, use **Record sample**.
Last samples show their time. Peaks include manual and automatic measurements.

- YouTube uses the existing local OAuth token. If missing, run
  `uv run python -m analytics auth` with the channel account. Live discovers
  [active broadcasts](https://developers.google.com/youtube/data/reference/rest/v3/liveBroadcasts/list)
  and uses [video details](https://developers.google.com/youtube/data/reference/rest/v3/videos#liveStreamingDetails.concurrentViewers)
  for counts. A missing count stays unknown. With multiple active broadcasts,
  start manually with the correct video ID. Only a matching live video is sampled.
- For Twitch, register an application in the Twitch developer console. Add
  `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` and `TWITCH_LOGIN` to the ignored
  Windows `.env` and restart Live. Use the broadcaster's login without the @.
  Live obtains an [app token](https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/#client-credentials-grant-flow)
  in memory and calls [Get Streams](https://dev.twitch.tv/docs/api/reference/streams).
  Missing credentials leave Twitch on manual entry.
- Each platform stays pinned to its first match for the session. Automatic titles
  prefer YouTube, then Twitch, then the local date and time. Manual titles win.
  The YouTube description preview appears on hover locally. Only titles, IDs,
  samples, scene roles and OBS telemetry are added to the Studio event stream.

After tracking finishes, wait for **Queue empty**
before closing Live if online. Unsent events retry on the next normal launch.
The last receipt means the VPS saved a batch. The scheduler imports batches roughly
once a minute between collections. **Studio → Streams** refreshes every minute.
Open means no finish event has arrived. Incomplete means sequence numbers are missing.
Results counts saved battles, votes counts accepted vote events, and chat counts
non-empty incoming messages. These counts do not measure unique people.

## Private markers and Journal

While tracking, use **Private markers** on the Live or Broadcast tab. Choose
**Now**, **30s ago**, **60s ago** or **120s ago**. The selection persists until
changed. Press any category once. No text is required. A time before the start
is clamped to the start. The older Ctrl+Alt+F3 moment control still works.
Its local note stays on Windows.

Under **Broadcast → Marker shortcuts**, choose an optional Ctrl+Shift+F1 to F12
combination per category and save. Shortcuts start disabled and only participate
in Live's keyboard filter during tracking. Keep the existing kill switch unchanged.
Shortcuts use the same backdating selection as the buttons.

Open **Studio → Streams** and select a broadcast title, or pick a stream in
**Journal**. After publication, reload Journal to see new markers and later results.
Each marker shows the game context available at that time and any linked saved
or replay results. Stream time uses the nearby OBS reading when available and
elapsed time since tracking began otherwise. Recording offsets are estimates
from [OBS recording status](https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md#getrecordstatus)
while following an active stream. A dash means there was no recent usable recording
sample, for example during a pause or across a Live restart. No file path is sent.

Choose **Note on marker** or **Note on battle** to attach an observation. Use
**Hypothesis** for a prediction. In **All observations**, choose a reference type
and provide a name, stable ID or URL. Use the suggested references for existing
channel videos, formats or Planner items where possible. **Debrief this stream**
accepts any combination of successes, problems, next changes, clip ideas and
enjoyment from 1 to 5. Each save adds a new entry. Use the filter to find entries.

Live sends only structured markers through its existing queue. Free text is entered
directly in the authenticated Studio journal and is visible to anyone with Studio
access. It stays in `journal.sqlite` on the persistent Studio state volume, separate
from Notion, Live, viewer overlays and the analytics copy. Preserve this file during
server migrations. Demo entries use a separate database.

## Scope and recovery

- Headless and dry-run sessions use a separate local preview journal and never sync.
  Normal Live journals manually started and OBS-detected broadcasts, including
  the active game at start. Closing Live leaves tracking open for recovery.
- Set the ignored file `data/live/sync.enabled` or launch with `RW_LIVE_SYNC=1`
  to enable uploads. Remove the file and unset the variable before launching
  to pause delivery. Tracked events continue to queue in `data/live/broadcasts.sqlite`.
  Keep this file for recovery. The normal Live logs and game history remain separate.
- The v1 event allowlist is in [live_events.py](../analytics/live_events.py).
  Game and battle details, replay statistics, effect and vote events, mode actions,
  scene roles and marker times can sync. Only aggregate chat counts leave Live.
  Chat text, viewer identifiers, replay paths and marker notes are excluded.
  The operator's title and other broadcast metadata go to Studio.
- The background worker runs a fixed receiver command over the existing
  `rw-vps` SSH alias with host key checking and no password prompts. The VPS
  needs the pipeline running and non-interactive Compose access. No public route
  or new credential is needed. Troubleshoot the alias under the same Windows
  account as Live if the queue grows. Retries back off to five minutes.
- The receiver validates up to 48 events and 256 KiB per batch, then acknowledges
  the digest after writing to `data/live-inbox`. Only the scheduler writes
  `live_events_v1` in DuckDB. It deduplicates by broadcast ID and sequence and
  removes batches after publishing the copy. Investigate scheduler logs and
  quarantined `.invalid` files if Studio lags. Live imports also update the
  copy timestamp. Use individual collection times to verify scheduled runs.

## Historical games

For a selected archived game with offset-aware times, run
`uv run python -m live.archive data/live/history/GAME_ID.json` locally.
This stages validated batches under `data/live/archive-staging/live-inbox`
without adding them to the upload queue. One game becomes one archive record,
with a deterministic ID, source archive and battle end times for saved results.
There is no evidence that each game represents a whole broadcast. Check for
preview games and overlap with tracked broadcasts before any separate import.
No historical transfer is enabled.

## Windows acceptance

Confirm recording alone stays idle. Start a real stream in OBS, check the platform
IDs and audience samples against the platform dashboards, save a battle and a
marker, then disconnect the upload connection. Restart Live before finishing.
Check the same title, try the configured break scene and reconnect. Stop streaming
in OBS, leave both apps open through the grace period and verify one finished
row in Streams with the expected counts, no missing sequence numbers and no
interruption to gameplay. Confirm preview activity stays off the hosted page.
