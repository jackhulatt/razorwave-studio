from datetime import date

import pandas as pd

from analytics import pipeline, playback, reports, strategy
from analytics.db import connect


def test_playback_revisions_and_gaps(monkeypatch):
    start, end = date(2026, 12, 1), date(2026, 12, 2)
    with connect(":memory:") as con:
        con.execute("""INSERT INTO video_playback_daily VALUES
            ('a', ?, 'WATCH', 0, 0, 0), ('a', ?, 'WATCH', 99, 80, 20),
            ('a', ?, 'EMBEDDED', 7, 1, 1), ('b', ?, 'WATCH', 25, 21, 99)""",
                    [start, end, end, end])
        data = pd.DataFrame([[end, "WATCH", 234, 161, 850], [end, "BROWSE", 176, 19, 35]],
                            columns=["day", "insightPlaybackLocationType", "views",
                                     "engagedViews", "estimatedMinutesWatched"])
        responses = iter([data, data, None, pd.DataFrame()])
        monkeypatch.setattr(reports, "video_playback", lambda *args: next(responses))
        for expected in [True, True, False, True]:
            assert pipeline.refresh_playback(con, None, "a", start, end) is expected
        sql = f"""SELECT location, views, engaged_pct, watch_share_pct FROM ({playback.SUMMARY})
                  WHERE video_id='a' ORDER BY location"""
        assert con.execute(sql, [start, end]).fetchall() == [
            ("BROWSE", 176, 10.8, 4.0), ("WATCH", 234, 68.8, 96.0)]
        assert con.execute(sql, [start, start]).fetchall() == [("WATCH", 0, None, None)]
        assert con.execute("SELECT views FROM video_playback_daily WHERE video_id='b'").fetchone() == (25,)


def test_weekly_playback_uses_weighted_rates_and_public_long_form(tmp_path):
    with connect(":memory:") as con:
        con.execute("""INSERT INTO videos(video_id, title, privacy, content_type)
                       VALUES ('a','Guide','public','long'), ('b','Draft','private','long')""")
        con.execute("""INSERT INTO video_playback_daily VALUES
            ('a','2026-11-29','WATCH',100,100,100),
            ('a','2026-11-30','WATCH',10,10,10), ('a','2026-12-01','WATCH',90,40,50),
            ('b','2026-12-01','BROWSE',8,1,1)""")
        report = strategy.weekly(con, tmp_path, date(2026, 12, 6)).read_text(encoding="utf8")
        assert "Guide | WATCH | 2 | 2026-11-30 | 2026-12-01 | 100 | 50 | 50.0 | 1.0 | 100.0" in report
        assert "Draft | BROWSE" not in report
