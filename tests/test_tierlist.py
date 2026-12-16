import json
from collections import Counter

import pytest

from chaos.chat import ChatMessage
from tierlist.catalogue import SANTA_TITLE, library, santa, templates
from tierlist.desk import Desk


def create(tmp_path, log=None):
    cards, _, _ = library(tmp_path)
    return Desk(tmp_path, templates(cards), cards, log if log else lambda e: None)


def send(desk, action, **kwargs):
    desk.command(dict(action=action, version=desk.version, **kwargs))
    return desk.hub.state()


def test_whole_pool_and_uneven_reveal(tmp_path):
    rows = santa()
    assert Counter(r["category"] for r in rows) == {"Uncommon": 48, "Rare": 53, "Epic": 42, "Golden Gift": 7}
    desk = create(tmp_path)
    assert len(desk.cards) == 150
    assert all(c["name"] and c["tier_roman"] and c["class_short"] != "?" for c in desk.cards.values())
    assert all(c["battles"] is None for c in desk.cards.values())
    for _ in range(150):
        s = send(desk, "rank", tier="B")
    assert not s["current"]
    assert s["order"] == [r["ship_id"] for r in rows]
    assert send(desk, "focus", tier="B", page=8)["page"] == 8
    with pytest.raises(ValueError):
        send(desk, "focus", tier="B", page=9)
    desk = create(tmp_path)
    assert desk.board["ranks"] == s["ranks"]
    assert send(desk, "undo")["current"] == rows[-1]["ship_id"]


def test_chat_resolves_per_person_and_platform(tmp_path):
    events = []
    desk = create(tmp_path, events.append)

    def vote(source, text):
        desk.chat(ChatMessage(source, "42", "Guest", text))

    vote("youtube", "B")
    send(desk, "vote")
    vote("twitch", "S")
    vote("twitch", "!a")
    vote("youtube", "hello")
    vote("youtube", "B")
    assert send(desk, "vote")["winners"] == ["A", "B"]
    vote("youtube", "S")
    k = desk.board["current"]
    s = send(desk, "rank", tier="F")
    assert s["results"][k] == ["A", "B"]
    assert not s["poll"] and not s["votes"]
    assert events[-1]["votes"] == {"A": 1, "B": 1}
    assert not send(desk, "undo")["results"]
    send(desk, "vote")
    assert not send(desk, "rank", tier="C")["results"]


def test_reorder_and_restore(tmp_path):
    desk = create(tmp_path)
    a, b, c = [k for k, _ in desk.board["items"][:3]]
    send(desk, "rank", tier="S")
    send(desk, "rank", tier="B")
    s = send(desk, "rank", key=a, tier="B")
    assert s["current"] == c and s["order"] == [b, a]
    assert send(desk, "undo")["order"] == [a, b]
    assert desk.board["ranks"][a] == "S"
    with pytest.raises(ValueError):
        desk.command(dict(version=0, action="rank", tier="F"))
    with pytest.raises(ValueError):
        send(desk, "rank", tier="Z")


def test_templates_and_independent_saves(tmp_path):
    desk = create(tmp_path)
    send(desk, "create", template="Maps", title="Map show")
    assert "Ocean" in dict(desk.board["items"])
    send(desk, "rank", tier="S")
    s = send(desk, "create", template="custom", title="Test", names="Småland\nTest entry")
    assert desk.cards[s["current"]]["class_short"] == "DD"
    send(desk, "labels", labels=list("123456"))
    with pytest.raises(ValueError):
        send(desk, "create", template="custom", title="Duplicates", names="a\nA")
    assert send(desk, "switch", title="Map show")["ranks"] == {"Archipelago": "S"}
    assert send(desk, "switch", title="Test")["labels"] == list("123456")
    assert send(desk, "switch", title=SANTA_TITLE)["ranks"] == {}


@pytest.mark.parametrize("old", ["Santa crates 2026", "2026 Santa Crate Reward Ships Tier List"])
def test_santa_title_keeps_saved_board(tmp_path, old):
    desk = create(tmp_path)
    send(desk, "rank", tier="A")
    desk.path.write_text(json.dumps({"active": old, "boards": {old: desk.board}}), encoding="utf8")
    renamed = create(tmp_path)
    assert renamed.hub.state()["active"] == "2026 Santa Crate Ship Tier List"
    assert renamed.board == desk.board
    assert json.loads(renamed.path.read_text(encoding="utf8"))["active"] == SANTA_TITLE
    assert send(renamed, "undo")["ranks"] == {}
