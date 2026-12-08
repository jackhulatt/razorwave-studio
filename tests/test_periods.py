from datetime import date, datetime

import pandas as pd

from analytics.periods import comeback_date, detect_comeback


def _videos(rows):
    return pd.DataFrame(rows, columns=["published_at", "game"])


def test_comeback_is_first_wows_upload_after_the_longest_break():
    v = _videos([
        (datetime(2022, 5, 1), "wows"), (datetime(2023, 12, 20), "wows"),
        (datetime(2025, 1, 10), "war_thunder"),          # other games don't end the break
        (datetime(2026, 2, 14), "wows"), (datetime(2026, 3, 1), "wows"),
        (datetime(2026, 12, 5), "wows"),                 # a shorter, later gap
    ])
    assert detect_comeback(v) == date(2026, 2, 14)


def test_no_comeback_without_a_long_break():
    v = _videos([(datetime(2026, 1, 1), "wows"), (datetime(2026, 2, 1), "wows")])
    assert detect_comeback(v) is None


def test_override_wins():
    v = _videos([(datetime(2026, 1, 1), "wows")])
    assert comeback_date(v, "2026-12-01") == date(2026, 12, 1)
