"""Facts across the replays folder for the side panel's cards. Synthetic replays only."""

from __future__ import annotations

from datetime import datetime

from live.replays.stats import ReplayStats, replay_files, ship_class, summarise
from tests.test_replays import header, write_replay

NOW = datetime(2026, 12, 11, 3, 0)            # a Friday


def folder(tmp_path, battles):
    """battles: (date, vehicle, ship_id, map, group); written into a per-version folder."""
    v = tmp_path / "15.11.0.0"
    v.mkdir(parents=True, exist_ok=True)
    for i, (when, vehicle, ship_id, map_, group) in enumerate(battles):
        write_replay(v / f"{i:03d}.wowsreplay", header(started=when, vehicle=vehicle, ship_id=ship_id,
                                                         map_=map_, group=group))
    return tmp_path


def test_files_skip_test_folders_and_the_live_temp_file(tmp_path):
    folder(tmp_path, [("10.12.2026 20:00:00", "PUSD510-Vampire-2", 1, "54_Faroe", "pvp")])
    (tmp_path / "_live_test").mkdir()
    write_replay(tmp_path / "_live_test" / "x.wowsreplay", header())
    write_replay(tmp_path / "15.11.0.0" / "temp.wowsreplay", header())
    assert [f.name for f, _ in replay_files(tmp_path)] == ["000.wowsreplay"]


def test_class_from_the_vehicle_code():
    codes = ("PUSD510-Vampire-2", "PASC710-Salem", "PRSB110-Sovetskaya-Rossiya", "PJSA110-Hakuryu",
             "PGSS110-U-2501", "odd")
    assert [ship_class(v) for v in codes] == ["DD", "CA", "BB", "CV", "SS", None]


def test_week_month_and_year_with_proper_ship_names(tmp_path):
    rows = [
        # this week (from Monday 7 Dec)
        ("08.12.2026 20:00:00", "PUSD510-Vampire-2", 1, "54_Faroe", "pvp"),
        ("09.12.2026 20:00:00", "PUSD510-Vampire-2", 1, "57_RioDeJaneiro", "pvp"),
        ("10.12.2026 21:00:00", "PFSC510-Colbert", 2, "57_RioDeJaneiro", "ranked"),
        # earlier this month
        ("02.12.2026 20:00:00", "PASC710-Salem", 3, "54_Faroe", "pvp"),
        # earlier this year
        ("14.01.2026 23:46:15", "PASC710-Salem", 3, "54_Faroe", "pvp"),
        ("15.01.2026 20:00:00", "PASC710-Salem", 3, "54_Faroe", "pvp"),
        # not counted: co-op
        ("10.12.2026 22:00:00", "PFSC510-Colbert", 2, "54_Faroe", "pve"),
    ]
    battles = ReplayStats().battles(folder(tmp_path, rows), ["pvp", "ranked"])
    out = summarise(battles, NOW, {1: "Vampire II"}.get)
    per = {p["key"]: p for p in out["periods"]}
    assert per["week"]["battles"] == 3 and per["week"]["top"][0] == {"name": "Vampire II", "battles": 2}
    assert per["week"]["top"][1]["name"] == "Colbert"              # no selector name: the file's own
    assert per["month"]["battles"] == 4 and per["month"]["ships"] == 3
    assert per["year"]["battles"] == 6 and per["year"]["top"][0]["name"] == "Salem"
    assert {m["name"]: m["battles"] for m in out["maps"]} == {"Rio de Janeiro": 2, "Faroe": 2}
    assert out["classes"] == {"DD": 2, "CA": 2}
    assert (out["month_label"], out["total"], out["since"]) == ("December", 6, "January 2026")


def test_a_period_with_the_same_battles_or_too_few_is_left_out(tmp_path):
    rows = [(f"0{d}.12.2026 20:00:00", "PUSD510-Vampire-2", 1, "54_Faroe", "pvp") for d in (8, 9)]
    rows += [("10.12.2026 20:00:00", "PUSD510-Vampire-2", 1, "54_Faroe", "pvp")]
    out = summarise(ReplayStats().battles(folder(tmp_path, rows), ["pvp"]), NOW)
    assert [p["key"] for p in out["periods"]] == ["week"]           # month and year only repeat it
    out = summarise(ReplayStats().battles(folder(tmp_path / "x", rows[:2]), ["pvp"]), NOW)
    assert out["periods"] == [] and out["maps"] == [] and out["classes"] == {}


def test_only_new_or_grown_files_are_read_again(tmp_path, monkeypatch):
    root = folder(tmp_path, [("10.12.2026 20:00:00", "PUSD510-Vampire-2", 1, "54_Faroe", "pvp")])
    half = root / "15.11.0.0" / "001.wowsreplay"
    half.write_bytes(b"\x12\x32")                                   # still being written
    rs = ReplayStats()
    assert len(rs.battles(root, ["pvp"])) == 1
    import live.replays.stats as stats
    reads = []
    real = stats.read_replay_header
    monkeypatch.setattr(stats, "read_replay_header", lambda f: reads.append(f.name) or real(f))
    rs.battles(root, ["pvp"])
    assert reads == []                                              # nothing new: nothing read
    write_replay(half, header(started="10.12.2026 21:00:00"))
    assert len(rs.battles(root, ["pvp"])) == 2 and reads == ["001.wowsreplay"]
