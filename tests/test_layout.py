"""The overlay's OBS sources: one per element, where each starts, which scene it belongs in."""

from __future__ import annotations

from live.app import DEFAULT_SETTINGS, clean_settings
from live.layout import GAME_BOX, SCENES, SOURCES, STAGE, obs_plan, page_path, scene_sources


def test_sources_fit_the_stage_and_have_unique_names_and_pages():
    assert len({s["name"] for s in SOURCES}) == len({s["label"] for s in SOURCES}) == len(SOURCES)
    assert len({s["url"] for s in SOURCES}) == len(SOURCES)
    for s in SOURCES:
        b = s["box"]
        assert b["x"] >= 0 and b["y"] >= 0 and b["w"] > 0 and b["h"] > 0, s["name"]
        assert b["x"] + b["w"] <= STAGE[0] and b["y"] + b["h"] <= STAGE[1], s["name"]
        assert set(s["scenes"]) <= set(SCENES)


def test_scenes_match_the_locked_layout():
    battle = [s["name"] for s in scene_sources("battle")]
    assert battle == ["widget", "battle-chat", "chaos", "masks", "alerts"]
    between = [s["name"] for s in scene_sources("between")]
    assert between[0] == "background" and {"card", "topic", "tonight", "frame"} <= set(between)
    assert "spin" not in between                         # the spin plays in the ship card
    frame = next(s for s in SOURCES if s["name"] == "frame")["box"]       # round the game, not over it
    assert frame["x"] < GAME_BOX["x"] and frame["x"] + frame["w"] > GAME_BOX["x"] + GAME_BOX["w"]


def test_plan_skips_pages_a_scene_already_has_whatever_the_host():
    have = ["http://127.0.0.1:8765/masks", "http://localhost:9999/el/widget", ""]
    plan = obs_plan("battle", have, "http://localhost:8765")
    assert [p["name"] for p in plan] == ["battle-chat", "chaos", "alerts"]
    assert plan[0]["url"] == "http://localhost:8765/el/battle-chat"
    assert plan[0]["box"] == {"x": 8, "y": 604, "w": 467, "h": 450}
    assert page_path("http://localhost:8765/banner?pos=tr") == "/banner?pos=tr"
    assert page_path("http://localhost:8765") == "/"


def test_tanks_moves_the_widget_and_chat_off_its_hud():
    ships, tanks = ({s["name"]: s["box"] for s in obs_plan("battle", [], "", title)}
                    for title in ("wows", "wot"))
    assert tanks["widget"] == {"x": 470, "y": 8, "w": 430, "h": 150}
    assert tanks["battle-chat"] == {"x": 8, "y": 446, "w": 467, "h": 450}
    assert ships["widget"]["x"] == 8 and ships["battle-chat"]["y"] == 604          # Warships unchanged
    assert {n for n in ships if ships[n] != tanks[n]} == {"widget", "battle-chat"}


def test_settings_from_the_layout_editor_are_dropped():
    old = {"hud": "flat", "widget": {"x": 1},
           "layout": {"battle": {"widget": {"x": 100}}},
           "obs": {"enabled": True, "battle_scene": "B", "camera_source": "Cam", "game_source": "WOWS"}}
    out = clean_settings({}, old)
    assert "layout" not in out and "widget" not in out
    assert out["obs"] == {**DEFAULT_SETTINGS["obs"], "enabled": True, "battle_scene": "B"}
