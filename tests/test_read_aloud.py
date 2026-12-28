"""Messages read out: what's taken from each event, the word list, holding, timing, and the voice itself."""

import io
import json
import time
import urllib.error
import urllib.request
import wave

import numpy as np
import pytest

from chaos.chat import ChatMessage, Removal
from live import voice as voices
from live.alerts import ASKED, GAP, READING, RUSH, VOICE_ALONE, VOICE_AT, VOICE_WAIT, Alerts, read_alert
from live.aloud import Words, spoken, spoken_name
from live.server import start_server
from live.voice import Take, Voice, as_wav, seconds
from tests.test_alerts import follow, youtube
from tests.test_live import make_app, profile  # noqa: F401 - fixtures
from tests.test_supporters import kofi, twitch


def sub(name="Ann", text="hello there", **data):
    return twitch("ReSub", cumulativeMonths=7, text=text, user={"id": name, "name": name}, **data)


def cheer(bits=100, **data):
    return twitch("Cheer", bits=bits, **data)


# -- what people wrote -------------------------------------------------------------------------
@pytest.mark.parametrize("msg, message", [
    (cheer(text="Cheer100 nice shot"), "nice shot"),
    (cheer(text="cheer50 cheer50"), None),
    (cheer(text="love the T34 and cheering"), "love the T34 and cheering"),
    (cheer(text="ignored", parts=[{"type": "cheermote", "text": "Cheer100", "bits": 100}, {"text": " nice "},
                                  {"text": "Kappa", "imageUrl": "https://x"}]), "nice"),
    (cheer(text="Cheer100 hello", parts=[{}, 3]), "hello"),                      # parts in no shape we know
    (youtube("SuperChat", message="hi :face-blue-smiling: Jack", amount="£5.00"), "hi Jack"),
    (youtube("MemberMileStone", months=3, message="still here"), "still here"),
    (youtube("NewSponsor", message="?"), None),
    (youtube("SuperSticker", message="?"), None),
    (cheer(text="see spam.com"), None),
    (kofi(), "secret words"),
    (kofi(isPublic=False), None),
])
def test_which_messages_are_taken(msg, message):
    card = read_alert(msg)
    assert card["message"] == message and "£" not in json.dumps(card)


def test_how_a_message_is_said():
    assert spoken("nooooooo way 😂😂 !!!!!!!!") == "noo way !!!"
    assert spoken("Café Zoë 100%") == "Café Zoë 100%"
    assert [spoken(t) for t in ("😂", "...", "", None, "привет как дела")] == [None] * 5
    words = Words("rude")
    assert spoken_name("quiet_captain_99", words) == "quiet captain 99"
    assert [spoken_name(n, words) for n in ("Whoever you are", None, "xX_rude_Xx", "山田")] == ["Someone"] * 4


# -- the word list -----------------------------------------------------------------------------
@pytest.mark.parametrize("text, held", [
    ("that was rude", True), ("RUDE!", True), ("r.u.d.e", True), ("r u d e", True), ("ruuuude", True),
    ("rudes", True), ("rüde", True), ("rud3", True), ("ru\u200bde", True), ("rudе", True), ("rude123", True),
    ("99rude", True), ("crude oil", False), ("rudest", False), ("true deal", False), ("hello", False),
    ("", False), (None, False),
    ("grimly", True), ("grim", True), ("a pilgrim", False), ("megabadger", True), ("two  words", True),
    ("two wordy", False), ("5nail", True), ("$nail!", True),
])
def test_the_word_list(text, held):
    assert Words("Rude\n\n grim* \n*badge*\ntwo words\nsnail\n***").found(text) is held


@pytest.mark.parametrize("text, held", [
    ("a badger", True), ("megabadger", True), ("b a d g e r", True), ("mega bad germs", False),
    ("wea sel", True), ("a wea selection", True), ("tweasel", False), ("g o t", True), ("go tonight", False),
    ("TheSnail_99", True), ("bigSnailFan", True), ("SNAIL", True), ("sNaIl", True), ("Thesnailer", False),
    ("snai1", True), ("sna1l", True), ("sna!l", True), ("bad9er", True),
    ("ʙᴀᴅɢᴇʀ", True), ("ｂａｄｇｅｒ", True),
    ("".join(chr(0x1F170 + ord(c) - 97) for c in "badger"), True),
    ("".join(chr(0x1F1E6 + ord(c) - 97) for c in "badger"), True), ("\U0001f170\U0001f171", False),
])
def test_spaces_and_letters_that_only_look_like_ours(text, held):
    assert Words("*badger*\nweasel*\ngot\nsnail").found(text) is held


def test_a_word_list_that_is_too_long():
    for bad in ("x" * 61, "\n".join(map(str, range(1001)))):
        with pytest.raises(ValueError):
            Words(bad)
    assert not Words("").found("anything")


def test_the_word_list_is_never_slow():
    words = Words("\n".join(f"*{'ab' * 9}{i}*" for i in range(200)))
    began = time.perf_counter()
    words.found("a.b " * 40)
    assert time.perf_counter() - began < 0.5


# -- the queue ---------------------------------------------------------------------------------
class Mouth:
    """A voice that's done when the test says so."""

    def __init__(self):
        self.asked, self.takes = [], []

    def __call__(self, text):
        self.asked.append(text)
        self.takes.append(Take())
        return self.takes[-1]

    def finish(self, wav=b"wav", lasts=4.0):
        take = self.takes[-1]
        take.wav, take.seconds = wav, lasts if wav else 0.0
        take.done.set()


@pytest.fixture
def alerts():
    now = [1000.0]
    a = Alerts({"ask": False}, clock=lambda: now[0], words="rude")
    a.now, a.voice = now, Mouth()
    return a


def later(a, by):
    a.now[0] += by
    a.tick()


def number(a, name, where="queue"):
    return next(c["id"] for c in a.state()[where] if c["name"] == name)


def test_the_card_waits_for_its_voice_and_stays_until_its_finished(alerts):
    alerts.arrives(sub())
    alerts.tick()
    assert alerts.current is None and alerts.voice.asked == ["Ann says: hello there"]
    alerts.voice.finish(lasts=12.0)
    later(alerts, 2)
    c = alerts.current
    assert c["voice"] == {"at": VOICE_AT, "seconds": 12.0} and c["seconds"] == VOICE_AT + 12 + 1
    assert alerts.said == (c["id"], b"wav") and "wav" not in json.dumps(alerts.state())
    alerts.skip()
    assert alerts.said is None
    alerts.set({"sound": False})                                 # nothing to wait for before it speaks
    alerts.arrives(sub("Bob"))
    later(alerts, GAP)
    alerts.voice.finish(lasts=1.0)
    alerts.tick()
    assert alerts.current["voice"]["at"] == VOICE_ALONE and alerts.current["seconds"] == READING
    assert alerts.take(alerts.current["id"])                     # the dashboard still plays the voice


def test_a_voice_that_fails_or_is_slow_never_holds_up_the_card(alerts):
    alerts.arrives(sub())
    alerts.tick()
    alerts.voice.finish(wav=None)
    alerts.tick()
    assert alerts.current["message"] == "hello there" and alerts.current["voice"] is None
    alerts.skip()
    alerts.arrives(sub("Bob"))
    later(alerts, GAP)
    later(alerts, VOICE_WAIT - 0.1)
    assert alerts.current is None
    later(alerts, 0.2)
    assert alerts.current["name"] == "Bob" and alerts.current["voice"] is None


def test_voices_are_made_ahead_one_at_a_time(alerts):
    for name in ("Ann", "Bob", "Cat", "Dee", "Eve"):
        alerts.arrives(sub(name))
    alerts.tick()
    alerts.tick()
    assert len(alerts.voice.asked) == 1
    for _ in range(6):
        alerts.voice.finish()
        alerts.tick()
    assert alerts.current["name"] == "Ann"
    assert [t.split()[0] for t in alerts.voice.asked] == ["Ann", "Bob", "Cat", "Dee"]


def test_what_isnt_read_out(alerts):
    alerts.set({"bits_min": 100})
    for msg in (cheer(99, text="too few"), follow(), twitch(), sub("Zed", text="😂")):
        alerts.arrives(msg)
    alerts.tick()
    assert alerts.voice.asked == [] and alerts.current["message"] == "too few"      # the card still shows it
    alerts.clear()
    for off in ({"read": False}, {"volume": 0}, {"messages": False}):
        a = Alerts({"ask": False, **off}, clock=lambda: 1.0)
        a.voice = Mouth()
        a.arrives(sub())
        a.tick()
        assert a.voice.asked == [] and a.current
    alerts.arrives(cheer(100, text="enough"))
    later(alerts, GAP)
    assert alerts.voice.asked == ["Ann says: enough"]


def test_ask_me_first(alerts):
    alerts.set({"ask": True})
    alerts.arrives(sub())
    alerts.arrives(twitch(user={"name": "Bob"}))
    alerts.tick()
    row = alerts.state()["queue"][0]
    assert alerts.current["name"] == "Bob"                       # everyone else goes past
    assert row["held"] and row["waits"] and alerts.state()["asking"] == 1 and alerts.voice.asked == []
    alerts.change("allow", row["id"])
    alerts.tick()
    alerts.voice.finish()
    alerts.skip()
    later(alerts, GAP)
    assert alerts.current["message"] == "hello there" and alerts.current["voice"]


def test_nobody_answers_or_he_leaves_it_out(alerts):
    alerts.set({"ask": True})
    alerts.arrives(sub())
    later(alerts, ASKED - 1)
    assert alerts.current is None
    later(alerts, 2)
    assert alerts.current["name"] == "Ann" and alerts.current["message"] is None
    alerts.skip()
    assert alerts.state()["past"][0]["held"]
    alerts.change("again_allow", number(alerts, "Ann", "past"))
    later(alerts, GAP)
    alerts.voice.finish()
    alerts.tick()
    assert alerts.current["message"] == "hello there" and alerts.current["voice"]
    alerts.skip()
    alerts.arrives(sub("Bob"))
    alerts.change("quiet", number(alerts, "Bob"), True)
    later(alerts, GAP)
    assert alerts.current["name"] == "Bob" and alerts.current["message"] is None
    alerts.skip()
    alerts.arrives(sub("Cat"))
    alerts.change("next", number(alerts, "Cat"))                 # shown now, but not what they wrote
    later(alerts, GAP)
    assert alerts.current["name"] == "Cat" and alerts.current["message"] is None


def test_a_listed_word_holds_the_message_but_not_the_card(alerts):
    alerts.arrives(sub(text="how r.u.d.e"))
    alerts.tick()
    assert alerts.current["name"] == "Ann" and alerts.current["message"] is None and alerts.voice.asked == []
    alerts.arrives(sub("Bob", text="fine"))
    alerts.set_words(Words("fine"))                              # the list counts for those already waiting
    assert alerts.state()["queue"][0]["listed"] and alerts.state()["words"] == 1
    alerts.test("sub")                                           # ours needs no OK
    alerts.set({"ask": True})
    assert [r["held"] for r in alerts.state()["queue"]] == [True, False]


def test_held_messages_dont_stop_follows(alerts):
    alerts.set({"ask": True})
    for n in range(RUSH + 2):
        alerts.arrives(sub(f"S{n}"))
    alerts.arrives(follow())
    alerts.tick()
    assert alerts.current["name"] == "Ann" and not alerts.rush


def test_nothing_is_read_while_hes_away(alerts):
    alerts.away = "wait"
    alerts.arrives(sub())
    alerts.arrives(follow("Bob"))
    alerts.tick()
    assert alerts.current["name"] == "Bob" and alerts.voice.asked == []
    assert alerts.state()["queue"][0]["waits"]
    alerts.skip()
    alerts.test("sub")                                           # his own test can be heard before the stream
    later(alerts, GAP)
    assert len(alerts.voice.asked) == 1
    alerts.voice.finish()
    alerts.tick()
    assert alerts.current["voice"]
    alerts.skip()
    alerts.away = "end"                                          # he won't be back: shown, not read
    later(alerts, GAP)
    assert alerts.current["name"] == "Ann" and alerts.current["message"] and alerts.current["voice"] is None
    assert len(alerts.voice.asked) == 1


def test_a_moderator_takes_the_message_away(alerts):
    alerts.set({"ask": True})
    for name, mid in (("Ann", "a"), ("Bob", "b"), ("Cat", "c")):
        alerts.arrives(sub(name, messageId=mid))
    alerts.arrives(youtube("SuperChat", message="hi"))
    left = lambda: [c["name"] for c in alerts.state()["queue"] if c["message"]]  # noqa: E731
    alerts.moderated("twitch", mid="a")
    assert left() == ["Bob", "Cat", "Bea"]
    alerts.moderated("twitch", uid="Bob")
    alerts.moderated("twitch", name="cat")
    alerts.moderated("twitch", uid="1")                          # the same number, but on the other site
    assert left() == ["Bea"]
    alerts.change("allow", number(alerts, "Bea"))
    alerts.tick()                                                # Ann, without her message
    alerts.skip()
    alerts.voice.finish()
    alerts.change("next", number(alerts, "Bea"))
    later(alerts, GAP)
    assert alerts.current["name"] == "Bea" and alerts.current["voice"]
    alerts.moderated("youtube", uid="1")                         # on screen: down, and the voice with it
    assert alerts.current is None and alerts.said is None and not alerts.state()["past"][0]["message"]


def test_the_settings():
    a = Alerts({"volume": 60, "bits_min": 5, "ask": "?", "read": False})
    assert (a.volume, a.bits_min, a.ask, a.read) == (60, 5, False, False)
    for bad in ({"volume": 151}, {"volume": -1}, {"bits_min": 0}, {"read": 1}):
        with pytest.raises(ValueError):
            a.set(bad)
    assert Alerts(a.to_dict()).to_dict() == a.to_dict()
    assert not Alerts().ask and Alerts({"ask": True}).ask        # nothing waits unless he says


# -- the app -----------------------------------------------------------------------------------
class FakeVoice:
    problem = ""

    def ask(self, text):
        take = Take()
        take.wav, take.seconds = b"RIFF" + text.encode(), 3.0
        take.done.set()
        return take

    def close(self):
        pass


def test_the_app(make_app, tmp_path):  # noqa: F811
    app = make_app()
    app.voice = FakeVoice()
    now = lambda: app.feed.state("live")["alerts"]  # noqa: E731
    assert app.handle("alert_words", {"text": "Rude\nrude\n"}) == {"text": "rude"}
    app.handle("alerts", {"ask": False})
    app.calls.put(("streamerbot", {"kind": "support", "data": sub()}))
    app.step()
    app.step()
    c = now()["current"]
    server = start_server(app, 0)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        sound = urllib.request.urlopen(f"{base}/live/voice/{c['id']}.wav").read()
        assert sound == b"RIFFAnn says: hello there"
        for gone in ("999.wav", "..%2Fsettings.json", ""):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(f"{base}/live/voice/{gone}")
        ask = urllib.request.Request(f"{base}/api/live/voice_try", b'{"text": "so rude"}', {"X-Live": "1"})
        assert json.loads(urllib.request.urlopen(ask).read())["listed"] is True
    finally:
        server.shutdown()
        server.server_close()
    app.on_hotkey("alert_skip")
    app.step()
    assert now()["current"] is None
    app.on_hotkey("alert_skip")                                  # nothing showing: nothing happens
    app.step()
    app.handle("settings", {"obs": {**app.settings["obs"], "break_scene": "BRB", "ending_scene": "Bye"}})
    for scene, away in (("BRB", "wait"), ("Bye", "end"), ("Game", "")):
        app.follower.scene = scene
        app.step()
        assert app.alerts.away == away
    app.handle("alerts", {"ask": True})
    app.calls.put(("streamerbot", {"kind": "support", "data": sub("Bob")}))
    app.step()
    app.calls.put(("streamerbot", {"kind": "removed", "data": Removal("twitch", "Bob")}))
    app.step()
    assert now()["asking"] == 0
    with pytest.raises(ValueError):
        app.try_voice({"text": "😂"})
    folder = tmp_path / "live"
    assert (folder / "alert-words.txt").read_text(encoding="utf-8") == "Rude\nrude\n"
    assert "hello" not in (folder / "alerts.json").read_text(encoding="utf-8")
    assert make_app(data_dir=folder).alerts.words.words == ["rude"]


# -- the voice ---------------------------------------------------------------------------------
def test_every_voice_is_as_loud():
    t = np.arange(24000) / 24000
    levels = []
    for gain in (.05, .9):
        quiet = np.zeros(12000)
        wav = as_wav(np.concatenate([quiet, gain * np.sin(2 * np.pi * 220 * t), quiet]), 24000)
        assert 1.1 < seconds(wav) < 1.2                          # the silence is gone
        with wave.open(io.BytesIO(wav)) as w:
            levels.append(np.abs(np.frombuffer(w.readframes(w.getnframes()), "<i2")).max())
    assert abs(int(levels[0]) - int(levels[1])) < 200
    with pytest.raises(ValueError):
        as_wav(np.zeros(100), 24000)


def test_kokoro_then_windows_then_silence(tmp_path, monkeypatch):
    log = []
    v = Voice(tmp_path, log.append)                              # Kokoro's files aren't there
    good = as_wav(np.sin(np.arange(24000) / 20), 24000)
    monkeypatch.setattr(v, "_by_windows", lambda text: good)
    take = v.ask("secret words")
    assert take.done.wait(5) and take.wav == good and "Windows" in v.problem
    monkeypatch.setattr(v, "_by_windows", lambda text: 1 / 0)
    take = v.ask("secret words")
    assert take.done.wait(5) and take.wav is None and v.problem == "The voice isn't working."
    monkeypatch.setattr(v, "_by_kokoro", lambda text: good)
    take = v.ask("secret words")
    assert take.done.wait(5) and take.wav == good and v.problem == ""
    assert [e["by"] for e in log] == ["windows", None, "kokoro"] and "secret" not in json.dumps(log)
    v.close()
    assert v.ask("late").done.wait(5)


def test_a_kokoro_that_stops(tmp_path, monkeypatch):
    for name in (voices.MODEL, voices.VOICES):
        (tmp_path / name).write_bytes(b"not a model")
    v = Voice(tmp_path)
    monkeypatch.setattr(v, "_by_windows", lambda text: b"")
    with pytest.raises(RuntimeError):
        v._by_kokoro("hello")                                    # its own process says what went wrong
    v.close()


# -- names and chat ----------------------------------------------------------------------------
def test_the_list_covers_names_on_cards(alerts):
    alerts.set_words(Words("fine"))
    alerts.voice = None
    alerts.arrives(sub("xX_fine_Xx", "hello"))
    later(alerts, GAP)
    assert alerts.current["name"] == "Someone" and alerts.current["message"] == "hello"
    shown = alerts._names({"name": "Ann", "line": "A gift for fine_99."})
    assert shown == {"name": "Ann", "line": "Thank you."}


def test_the_list_covers_the_side_panel(make_app, tmp_path):  # noqa: F811
    app = make_app()

    def lines():
        return [(x["name"], x["text"]) for x in app.feed.state("chat")["lines"]]

    app.handle("alert_words", {"text": "rude"})
    app.chat_in(ChatMessage("twitch", "1", "Ann", "hello"))
    app.chat_in(ChatMessage("twitch", "2", "Bob", "that's r.u.d.e"))
    app.chat_in(ChatMessage("youtube", "3", "rude_99", "hi"))
    assert lines() == [("Ann", "hello")]
    app.handle("alert_words", {"text": "hello"})                # a change counts for what's already there
    assert lines() == [("Bob", "that's r.u.d.e"), ("rude_99", "hi")]
    app.handle("supporter_add", {"name": "Hello", "source": "kofi"})
    app.handle("supporter_add", {"name": "Cat", "source": "kofi"})
    assert {p["name"]: p["listed"] for p in app._thanked()["people"]} == {"Hello": True, "Cat": False}
