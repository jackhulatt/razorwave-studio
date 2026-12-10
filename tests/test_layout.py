"""The stream layout: one layout per scene, checked, merged, moved over from the old settings."""

from __future__ import annotations

import copy

import pytest

from live.app import DEFAULT_SETTINGS, clean_settings
from live.layout import DEFAULT_LAYOUT, ELEMENTS, clean_layout, full_layout, obs_items


def test_defaults_fit_the_stage_and_match_the_locked_layout():
    for scene, names in ELEMENTS.items():
        for name in names:
            b = DEFAULT_LAYOUT[scene][name]
            assert b["x"] >= 0 and b["y"] >= 0 and b["x"] + b["w"] <= 2560 and b["y"] + b["h"] <= 1440, name
    battle = DEFAULT_LAYOUT["battle"]
    cam = battle["cam"]
    assert (cam["x"], cam["y"], cam["w"], cam["h"]) == (8, 604, 720, 450)
    assert (battle["chat"]["x"], battle["chat"]["y"]) == (445, 1070)
    assert DEFAULT_LAYOUT["between"]["framed"] is True


def test_partial_changes_merge_and_never_touch_the_defaults():
    pristine = copy.deepcopy(DEFAULT_LAYOUT)
    out = clean_layout({"between": {"chat": {"h": 300, "show": False}, "framed": False}}, DEFAULT_LAYOUT)
    assert out["between"]["chat"]["h"] == 300 and out["between"]["chat"]["show"] is False
    assert out["between"]["chat"]["x"] == DEFAULT_LAYOUT["between"]["chat"]["x"]
    assert out["between"]["framed"] is False and out["battle"] == DEFAULT_LAYOUT["battle"]
    assert DEFAULT_LAYOUT == pristine


@pytest.mark.parametrize("bad", [
    {"intermission": {}},                                   # old screen name
    {"battle": {"game": {"x": 0}}},                         # no game frame in battle
    {"battle": {"widget": {"x": 2400}}},                    # runs off the right edge
    {"battle": {"widget": {"w": 10}}},                      # too small
    {"battle": {"widget": {"x": "left"}}},
    {"battle": {"widget": {"x": True}}},
    {"battle": {"widget": {"z": 1}}},
    {"battle": "everything"},
    "left",
])
def test_bad_layouts_are_refused(bad):
    with pytest.raises(ValueError):
        clean_layout(bad, DEFAULT_LAYOUT)


def test_old_settings_move_over_only_when_jack_had_moved_them():
    # never dragged: the placeholders give way to the new defaults
    untouched = full_layout({"intermission": {"info": {"x": 40, "y": 200, "scale": 1}}},
                            {"x": 24, "y": 24, "scale": 1})
    assert untouched == DEFAULT_LAYOUT
    # dragged: the spot (and the size, from the scale) comes along
    moved = full_layout({"intermission": {"panel": {"x": 1500, "y": 300, "scale": 0.5}}},
                        {"x": 60, "y": 40, "scale": 1.0})
    assert (moved["between"]["panel"]["x"], moved["between"]["panel"]["w"]) == (1500, 320)
    assert (moved["battle"]["widget"]["x"], moved["battle"]["widget"]["y"]) == (60, 40)
    # garbage falls back to the defaults instead of stopping the app
    assert full_layout({"battle": {"widget": {"x": 99999}}, "between": "?"}) == DEFAULT_LAYOUT


def test_settings_file_from_before_the_editor_loads():
    old = {"widget": {"x": 24, "y": 24, "scale": 1.0}, "hud": "flat",
           "layout": {"intermission": {"info": {"x": 40, "y": 200, "scale": 1.0}}}}
    out = clean_settings({}, old)
    assert "widget" not in out and out["layout"] == DEFAULT_LAYOUT and out["hud"] == "flat"
    assert clean_settings({}, DEFAULT_SETTINGS)["layout"] == DEFAULT_LAYOUT


def test_obs_items_follow_the_layout():
    lay = copy.deepcopy(DEFAULT_LAYOUT)
    assert obs_items(lay, "battle", "", "") == []
    battle = obs_items(lay, "battle", "Camera", "Game")      # the game stays full screen in battle
    assert battle == [{"source": "Camera", "box": [8, 604, 720, 450], "show": True, "crop": True}]
    between = obs_items(lay, "between", "Camera", "Game")
    assert between[1] == {"source": "Game", "box": [24, 24, 1920, 1080], "show": True, "crop": False}
    lay["between"]["framed"] = False
    assert obs_items(lay, "between", "", "Game")[0]["box"] == [0, 0, 2560, 1440]
