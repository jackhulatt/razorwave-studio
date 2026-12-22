# Live broadcasts in Studio

In normal Windows Live, open **Broadcast**, enter a title and choose **Start tracking**.
Topic, preset, YouTube video ID and Twitch stream ID are optional. Starting or
finishing tracking leaves OBS alone. Use one broadcast across games. If Live
restarts, the current broadcast and break state resume automatically.

Use **Start break** and **Finish break** to mark the interval. Capture continues
through breaks. Enter concurrent viewers only when known. Zero is a measurement.
Studio shows the largest recorded sample per platform and a dash when none exists.
Sampling is manual for M1. [YouTube's video resource](https://developers.google.com/youtube/data/docs/videos#liveStreamingDetails.concurrentViewers)
can omit concurrent viewers when counts are hidden or a stream ends.
[Twitch Get Streams](https://dev.twitch.tv/docs/api/reference/#get-streams)
provides viewer_count while live. Automatic polling would require platform access
and handling missing samples separately.

Wait for replay results, choose **Finish tracking**, then wait for **Queue empty**
before closing Live if online. Unsent events retry on the next normal launch.
The last receipt means the VPS saved a batch. The scheduler imports batches roughly
once a minute between collections. **Studio → Streams** refreshes every minute.
Open means no finish event has arrived. Incomplete means sequence numbers are missing.
Results counts saved battles, votes counts accepted vote events, and chat counts
non-empty incoming messages. These counts do not measure unique people.

## Scope and recovery

- Headless and dry-run sessions use a separate local preview journal and never sync.
  In normal Live, only explicitly tracked broadcasts enter the journal, including
  the active game at start. Closing Live leaves tracking open until explicitly finished.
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

Track one intended broadcast, save a battle and a marker, then disconnect
the upload connection. Restart Live before finishing. Check the same title,
record a known audience sample and reconnect. Finish once. Verify one finished
row in Streams with the expected counts, no missing sequence numbers and no
interruption to gameplay. Confirm preview activity stays off the hosted page.
