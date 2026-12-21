import json

import pandas as pd

from dashboard.insights.common import apply_corrections, corrections_path, read_corrections
from dashboard.insights.peers import efficiency, signal


def test_read_corrections_ignores_bad_entries(tmp_path):
    path = tmp_path / "formats.json"
    path.write_text(
        json.dumps(
            {
                "a": {"format": "idiots_guide", "effort": 4},
                "b": {"format": "made_up", "effort": -1},
                "c": "nonsense",
            }
        )
    )
    fixes = read_corrections(path)
    assert fixes["a"] == {"format": "idiots_guide", "effort": 4}
    assert fixes["b"] == {"format": None, "effort": None}
    assert "c" not in fixes
    assert read_corrections(tmp_path / "missing.json") == {}
    (tmp_path / "broken.json").write_text("{")
    assert read_corrections(tmp_path / "broken.json") == {}


def test_corrections_path_prefers_the_mounted_file(monkeypatch, tmp_path):
    monkeypatch.setenv("RW_STUDIO_FORMATS", str(tmp_path / "studio.json"))
    assert corrections_path(False) == tmp_path / "studio.json"
    assert corrections_path(True).name == "formats-demo.json"


def test_apply_corrections_overrides_format_and_adds_effort():
    videos = pd.DataFrame({"video_id": ["a", "b"], "format": ["other", "crate_opening"]})
    out = apply_corrections(videos, {"a": {"format": "idiots_guide", "effort": 6}})
    assert out["format"].tolist() == ["idiots_guide", "crate_opening"]
    assert out["auto_format"].tolist() == ["other", "crate_opening"]
    assert out["manual_format"].tolist() == [True, False]
    assert out["effort_hours"].iloc[0] == 6 and pd.isna(out["effort_hours"].iloc[1])
    assert out["format_label"].iloc[0] == "Idiot's Guide"


def test_peer_signal_thresholds():
    assert signal(1.5) == "Ahead of peers"
    assert signal(1.2) == "In line"
    assert signal(0.6) == "Behind peers"
    assert signal(None) is None
    assert signal(float("nan")) is None


def test_efficiency_by_format():
    rows = pd.DataFrame(
        {
            "id": ["a", "b", "c"],
            "format": ["Guide", "Guide", "Other"],
            "efficiency": [2.0, 4.0, None],
            "effort": [5.0, 3.0, None],
        }
    )
    eff = efficiency(rows)
    assert eff.to_dict("records") == [{"format": "Guide", "videos": 2, "median": 3.0, "effort": 4.0}]
    assert efficiency(rows.iloc[2:]).empty
