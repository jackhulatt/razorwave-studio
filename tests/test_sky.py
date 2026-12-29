import re

import pytest
from test_live import make_app, profile  # noqa: F401  (fixtures)

from live.server import WEB_DIR
from live.sky import CLEAR, DUSK, EACH, FIRST, SKIES, sky_at

SCENES = {"battle_scene": "Battle", "between_scene": "Port", "wot_battle_scene": "Tank battle",
          "wot_between_scene": "Garage", "starting_scene": "Starting soon"}


@pytest.mark.parametrize("minutes, sky", [
    (None, DUSK), (0, 0), (29.99, 0), (30, 1), (44.99, 1), (45, 2), (60, 3), (75, 4), (90, 5), (105, 6),
    (120, 7), (134.99, 7), (135, 0), (149.99, 0), (150, 1), (255, 0), (600, 7)])
def test_the_sky_for_the_time_streamed(minutes, sky):
    assert sky_at(None if minutes is None else int(minutes * 60000)) == sky


def stream(app, minutes):
    app.monitor.stream = {} if minutes is None else {"duration_ms": minutes * 60000}
    app._move_sky()
    return app.sky


def phases(app, monkeypatch):
    return lambda name: monkeypatch.setattr(type(app.session), "phase", name)


def test_the_sky_only_changes_in_battle(make_app, monkeypatch):  # noqa: F811
    app = make_app()
    phase = phases(app, monkeypatch)
    assert app.state()["sky"] == DUSK
    assert stream(app, 1) == 0                       # going live is the one change that doesn't wait
    assert stream(app, 40) == 0                      # still in port
    phase("battle")
    assert stream(app, 40) == 1
    phase("result")
    assert stream(app, 80) == 1
    phase("battle")
    assert stream(app, 80) == 4                      # straight to the sky for now
    phase("between")
    assert stream(app, None) == DUSK                 # not streaming any more


def test_the_scene_in_obs_decides_what_is_on_screen(make_app, monkeypatch):  # noqa: F811
    app = make_app()
    phase = phases(app, monkeypatch)
    app.settings["obs"].update(SCENES, enabled=True)
    now = [100.0]
    app.follower.clock = lambda: now[0]

    def see(scene):
        app.follower.see(scene)
        return stream(app, FIRST + EACH)

    phase("battle")                     # the game says battle, but OBS is still on the port
    stream(app, 1)
    assert see("Port") == 0
    now[0] += 60
    assert see("Garage") == 0
    assert see("Battle") == 0                        # OBS may still be fading
    now[0] += CLEAR
    assert see("Battle") == 2
    phase("between")
    app.sky = 0
    assert see("Starting soon") == 0
    now[0] += CLEAR
    assert see("Starting soon") == 2                 # a full-screen page: no port to see it


def test_the_pages_have_every_sky():
    look = (WEB_DIR / "look.js").read_text(encoding="utf-8")
    names = re.findall(r'"?([a-z-]+)"?: (?:"#\w{6}"|BACKDROPS\.nightfall)',
                       re.search(r"const SKIES = \{(.*?)\};", look, re.S)[1])
    assert len(names) == SKIES and names[DUSK] == "dusk"
    css = (WEB_DIR / "look.css").read_text(encoding="utf-8")
    assert re.findall(r'\[data-sky="([a-z-]+)"\]', css) == [n for n in names if n != "dusk"]
    preview = (WEB_DIR / "preview.html").read_text(encoding="utf-8")
    listed = re.search(r'\$\("sky"\)\.innerHTML = \[(.*?)\]', preview, re.S)[1]
    assert len(re.findall(r'"[^"]+"', listed)) == SKIES
