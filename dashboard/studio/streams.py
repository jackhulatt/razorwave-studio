"""Read a small summary of the latest broadcasts from Studio's published copy."""

import json

from analytics.db import connect
from dashboard.studio.formats import studio_database


def recent(settings, demo):
    path = studio_database(settings, demo)
    if not path.is_file():
        return []
    with connect(path, read_only=True, lock_timeout_s=4) as con:
        if not con.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name='live_events_v1'"
        ).fetchone()[0]:
            return []
        rows = con.execute("""
            WITH latest AS (
              SELECT session_id, at_utc AS started, payload AS metadata
              FROM live_events_v1 WHERE seq=1 ORDER BY at_utc DESC LIMIT 100
            )
            SELECT session_id, started, metadata,
              max(at_utc) FILTER (kind='end') AS ended, max(at_utc) AS updated,
              count(*) AS events, max(seq)-count(*) AS gaps,
              count(*) FILTER (kind='battle_result') AS battles,
              count(*) FILTER (kind IN ('moment_marked','marker')) AS markers,
              count(*) FILTER (kind='vote_cast') AS votes,
              sum((payload->>'messages')::BIGINT) FILTER (kind='chat') AS messages,
              max((payload->>'viewers')::BIGINT) FILTER
                (kind IN ('sample','audience') AND payload->>'platform'='youtube') AS youtube_peak,
              max((payload->>'viewers')::BIGINT) FILTER
                (kind IN ('sample','audience') AND payload->>'platform'='twitch') AS twitch_peak,
              arg_max(payload, seq) FILTER
                (kind='platform' AND payload->>'platform'='youtube') AS youtube_info,
              arg_max(payload, seq) FILTER
                (kind='platform' AND payload->>'platform'='twitch') AS twitch_info,
              arg_max(payload, seq) FILTER (kind='obs') AS stream_health,
              string_agg(DISTINCT payload->>'mode', ', ') FILTER (kind='game_start') AS modes
            FROM live_events_v1 JOIN latest USING(session_id)
            GROUP BY session_id, started, metadata ORDER BY started DESC
        """)
        fields = [c[0] for c in rows.description]
        result = [dict(zip(fields, row, strict=True)) for row in rows.fetchall()]
    for row in result:
        meta = row["metadata"] = json.loads(row["metadata"])
        for platform in ("twitch", "youtube"):
            raw = row.pop(platform + "_info")
            if raw:
                info = json.loads(raw)
                meta[platform] = info["stream_id"]
                meta[platform + "_title"] = info["title"]
                if meta["source"] == "obs":
                    meta["title"] = info["title"]
        row["stream_health"] = json.loads(row["stream_health"] or "{}")
    return result
