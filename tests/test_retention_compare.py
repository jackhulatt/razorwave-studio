import pandas as pd
import pytest

from dashboard.insights.retention import at, checkpoints, median_curve


def curve(points):
    return pd.DataFrame(points, columns=["elapsed_ratio", "audience_watch_ratio"])


def test_at_interpolates_between_reported_points():
    c = curve([(0.01, 1.0), (0.5, 0.6), (1.0, 0.2)])
    assert at(c, 0.25) == pytest.approx(1.0 - 0.4 * (0.24 / 0.49))
    assert at(c, 1.0) == pytest.approx(0.2)


def test_at_refuses_points_without_a_measurement():
    c = curve([(0.1, 0.9), (1.0, 0.3)])
    assert at(c, 0.05) is None
    assert at(c, 1.5) is None
    assert at(curve([]), 0.5) is None


def test_checkpoints_convert_seconds_using_the_video_length():
    c = curve([(0.01, 1.0), (1.0, 0.0)])
    marks = checkpoints(c, 600)  # 0:30 is 5% of a ten-minute video
    assert marks["At 0:30"] == pytest.approx(1.0 - (0.05 - 0.01) / 0.99)
    assert marks["At the end"] == pytest.approx(0.0)
    assert checkpoints(c, 20)["At 0:30"] is None  # shorter than 30 seconds
    assert checkpoints(c, 0)["At 0:30"] is None


def test_median_curve_uses_one_format_and_can_leave_a_video_out():
    ret = pd.DataFrame(
        {
            "video_id": ["a", "a", "b", "b", "c", "c", "d", "d"],
            "format": ["guide"] * 6 + ["crate"] * 2,
            "elapsed_ratio": [0.5, 1.0] * 4,
            "audience_watch_ratio": [0.6, 0.2, 0.4, 0.1, 0.8, 0.3, 0.9, 0.9],
        }
    )
    med = median_curve(ret, "guide")
    assert med["audience_watch_ratio"].tolist() == [0.6, 0.2]
    assert med["videos"].tolist() == [3, 3]
    without = median_curve(ret, "guide", exclude=["c"])
    assert without["audience_watch_ratio"].tolist() == [pytest.approx(0.5), pytest.approx(0.15)]
