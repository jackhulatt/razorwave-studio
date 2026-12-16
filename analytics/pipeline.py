"""Backfill and daily refresh jobs."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from . import reports, youtube
from .auth import build_clients
from .classify import content_type, video_format, video_game
from .config import Settings
from .db import connect, log_run, upsert

log = logging.getLogger(__name__)

RENAME = {
    "estimatedMinutesWatched": "minutes_watched",
    "averageViewDuration": "avg_view_duration_s",
    "averageViewPercentage": "avg_view_pct",
    "engagedViews": "engaged_views",
    "subscribersGained": "subs_gained",
    "subscribersLost": "subs_lost",
    "creatorContentType": "yt_content_type",
    "elapsedVideoTimeRatio": "elapsed_ratio",
    "audienceWatchRatio": "audience_watch_ratio",
    "relativeRetentionPerformance": "relative_retention",
    "insightTrafficSourceType": "source",
    "insightPlaybackLocationType": "location",
    "videoThumbnailImpressions": "impressions",
    "videoThumbnailImpressionsClickRate": "ctr",
    "video": "video_id",
}


def _clean(df: pd.DataFrame | None, **extra) -> pd.DataFrame | None:
    if df is None or df.empty:
        return None
    df = df.rename(columns=RENAME)
    if "day" in df.columns:
        df["day"] = pd.to_datetime(df["day"]).dt.date
    for k, v in extra.items():
        df[k] = v
    return df


def _yesterday() -> date:
    # Analytics data for "today" is partial, so stop at yesterday (UTC).
    return datetime.now(UTC).date() - timedelta(days=1)


def tag_videos(df: pd.DataFrame) -> pd.DataFrame:
    """Add content_type, format and game columns from duration, live flag, YouTube label and title."""
    df = df.copy()
    yt = [t if isinstance(t, str) else None for t in df["yt_content_type"]]
    df["content_type"] = [content_type(d, live, t)
                          for d, live, t in zip(df["duration_s"], df["was_live"], yt, strict=True)]
    df["format"] = [video_format(t, c) for t, c in zip(df["title"], df["content_type"], strict=True)]
    df["game"] = [video_game(t, tg or "") for t, tg in zip(df["title"], df["tags"], strict=True)]
    return df


def infer_yt_type(video_id: str, duration_s: int, was_live: bool) -> str | None:
    """YouTube-style content type when the Analytics API won't label a video."""
    if was_live:
        return "LIVE_STREAM"
    if duration_s > 180:  # Shorts are capped at 3 minutes
        return "VIDEO_ON_DEMAND"
    short = youtube.is_short(video_id)
    if short is None:
        return None  # fall back to the duration heuristic in classify.content_type
    return "SHORTS" if short else "VIDEO_ON_DEMAND"


def refresh_catalogue(con, data_client, analytics_client) -> tuple[dict, pd.DataFrame]:
    """Channel snapshot + every upload, with format and game tags."""
    channel = youtube.fetch_channel(data_client)
    upsert(con, "channel_snapshots", pd.DataFrame([{
        "snapshot_date": datetime.now(UTC).date(),
        **{k: channel[k] for k in ("channel_id", "title", "subscriber_count", "view_count",
                                   "video_count")},
    }]))

    ids = youtube.fetch_video_ids(data_client, channel["uploads_playlist"])
    videos = youtube.fetch_videos(data_client, ids)
    if videos.empty:
        return channel, videos

    # The Analytics API rejects video x creatorContentType for channel reports, so we label
    # content types ourselves (live flag, duration, and the /shorts/ URL check).
    videos["yt_content_type"] = [
        infer_yt_type(vid, dur, live)
        for vid, dur, live in zip(videos["video_id"], videos["duration_s"], videos["was_live"],
                                  strict=True)
    ]
    videos = tag_videos(videos)
    upsert(con, "videos", videos)
    log.info("Catalogue: %d videos", len(videos))
    return channel, videos


def refresh_video(con, analytics_client, video_id: str, start: date, end: date,
                  deep: bool) -> None:
    """Daily metrics for [start, end]; retention and traffic (lifetime) when deep=True."""
    if start > end:
        return
    upsert(con, "video_daily",
           _clean(reports.video_daily(analytics_client, video_id, start, end), video_id=video_id))
    if deep:
        upsert(con, "video_retention",
               _clean(reports.video_retention(analytics_client, video_id, start_of(con, video_id),
                                              end), video_id=video_id))
        upsert(con, "video_traffic",
               _clean(reports.video_traffic(analytics_client, video_id, start_of(con, video_id),
                                            end), video_id=video_id))


def refresh_engaged(con, analytics_client, video_id: str, start: date, end: date) -> bool:
    """Daily engaged views for [start, end]. Returns False if YouTube rejects the metric."""
    if start > end:
        return True
    df = reports.video_engaged_views(analytics_client, video_id, start, end)
    if df is None:
        return False
    upsert(con, "video_daily", _clean(df, video_id=video_id))
    return True


def refresh_playback(con, client, video_id: str, start: date, end: date) -> bool:
    """Replace reported days atomically. Keep earlier data when YouTube omits a day."""
    if start > end:
        return True
    raw = reports.video_playback(client, video_id, start, end)
    if raw is None:
        return False
    rows = _clean(raw, video_id=video_id)
    if rows is not None:
        con.begin()
        try:
            con.execute("DELETE FROM video_playback_daily WHERE video_id=? AND day IN "
                        "(SELECT unnest(?))", [video_id, rows.day.unique().tolist()])
            upsert(con, "video_playback_daily", rows)
            con.commit()
        except Exception:
            con.rollback()
            raise
    return True


def start_of(con, video_id: str) -> date:
    rows = con.execute("SELECT CAST(published_at AS DATE) FROM videos WHERE video_id = ?",
                       [video_id]).fetchall()
    return rows[0][0]


def run(settings: Settings, mode: str = "daily") -> None:
    """mode='backfill' pulls full history; mode='daily' re-fetches the recent window."""
    con = connect(settings.db_path)
    try:
        data_client, analytics_client = build_clients(settings)
        channel, videos = refresh_catalogue(con, data_client, analytics_client)
        end = _yesterday()
        channel_start = pd.Timestamp(channel["published_at"]).date()
        window_start = end - timedelta(days=settings.refresh_days - 1)
        ch_start = channel_start if mode == "backfill" else window_start

        upsert(con, "channel_daily",
               _clean(reports.channel_daily(analytics_client, ch_start, end)))
        upsert(con, "channel_daily_by_type",
               _clean(reports.channel_daily_by_type(analytics_client, ch_start, end)))

        have_data = {r[0] for r in con.execute("SELECT DISTINCT video_id FROM video_daily").fetchall()}
        # Videos with no engaged views stored yet get their full history once (this is how
        # databases from before engaged views were added are backfilled, automatically).
        have_engaged = {r[0] for r in con.execute(
            "SELECT DISTINCT video_id FROM video_daily WHERE engaged_views IS NOT NULL").fetchall()}
        engaged_ok = True
        playback_ok = True
        last_playback = dict(con.execute(
            "SELECT video_id, max(day) FROM video_playback_daily GROUP BY video_id").fetchall())
        pacific_end = pd.Timestamp.now(tz="America/Los_Angeles").date() - timedelta(days=1)
        weekly_deep = datetime.now(UTC).weekday() == 0  # Mondays: refresh everything
        for v in videos.itertuples():
            published = v.published_at.date()
            new = v.video_id not in have_data
            start = published if (mode == "backfill" or new) else max(published, window_start)
            recent = (end - published).days <= 60
            deep = mode == "backfill" or new or recent or weekly_deep
            refresh_video(con, analytics_client, v.video_id, start, end, deep)
            if playback_ok:
                first = v.published_at.tz_localize("UTC").tz_convert("America/Los_Angeles").date()
                if mode != "backfill" and v.video_id in last_playback:
                    # Revisit provisional days and catch up after missed runs.
                    first = max(first, min(last_playback[v.video_id],
                                           pacific_end - timedelta(days=settings.refresh_days - 1)))
                playback_ok = refresh_playback(con, analytics_client, v.video_id, first, pacific_end)
            if engaged_ok:
                e_start = start if v.video_id in have_engaged else published
                engaged_ok = refresh_engaged(con, analytics_client, v.video_id, e_start, end)
                if not engaged_ok:
                    log.warning("YouTube rejected engagedViews; skipping it for the rest of this run")

        detail = f"{len(videos)} videos"
        if not playback_ok:
            detail += " (playback location report unavailable for part or all of this run)"
            log.warning(detail)
        log_run(con, mode, "ok", detail)
        log.info("%s run complete", mode)
    except Exception as e:
        log_run(con, mode, "error", repr(e)[:500])
        raise
    finally:
        con.close()


def reclassify(settings: Settings) -> int:
    """Re-apply title rules after editing classify.py, without calling the API."""
    con = connect(settings.db_path)
    df = con.execute("SELECT video_id, title, tags, duration_s, was_live, yt_content_type "
                     "FROM videos").df()
    df = tag_videos(df)
    con.register("_r", df[["video_id", "content_type", "format", "game"]])
    con.execute("UPDATE videos SET content_type = _r.content_type, format = _r.format, "
                "game = _r.game FROM _r WHERE videos.video_id = _r.video_id")
    con.close()
    return len(df)


def export(settings: Settings) -> list[str]:
    """Write every table and view to Parquet, for copying off the VPS or sharing with Claude."""
    con = connect(settings.db_path)
    settings.export_dir.mkdir(parents=True, exist_ok=True)
    names = [r[0] for r in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()]
    for name in names:
        out = settings.export_dir / f"{name}.parquet"
        con.execute(f"COPY (SELECT * FROM {name}) TO '{out.as_posix()}' (FORMAT parquet)")
    con.close()
    return names


def copy_db(settings: Settings) -> str:
    """Write a consistent copy of the database to data/copy/razorwave.duckdb.

    Copying the live file while the pipeline is writing can give a broken copy, so the
    scheduler makes this one after each daily run. Pull it to your PC with scripts/vps.ps1.
    """
    import duckdb

    out = settings.copy_db_path
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    connect(settings.db_path).close()  # wait for the lock and bring the schema up to date
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH '{settings.db_path.as_posix()}' AS src (READ_ONLY)")
        con.execute(f"ATTACH '{tmp.as_posix()}' AS dst")
        con.execute("COPY FROM DATABASE src TO dst")
    finally:
        con.close()
    tmp.replace(out)
    return str(out)


def import_reach(settings: Settings, path: str) -> int:
    """Load thumbnail impressions and CTR exported from YouTube Studio (e.g. via vidIQ).

    The Analytics API doesn't serve these metrics for this channel. Accepts a JSON list of
    {"videoId"|"video_id", "thumbnailImpressions"|"impressions", "thumbnailCtrPercentage"|"ctr"}
    objects, or an object with that list under "videos".
    """
    import json

    raw = json.loads(open(path, encoding="utf-8").read())
    rows = raw.get("videos", raw) if isinstance(raw, dict) else raw
    df = pd.DataFrame([{
        "video_id": r.get("video_id") or r.get("videoId"),
        "impressions": r.get("impressions", r.get("thumbnailImpressions")),
        "ctr": r.get("ctr", r.get("thumbnailCtrPercentage")),
    } for r in rows])
    df = df.dropna(subset=["video_id"])
    df["imported_at"] = datetime.now(UTC).replace(tzinfo=None)
    con = connect(settings.db_path)
    n = upsert(con, "video_reach", df)
    con.close()
    return n
