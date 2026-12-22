from datetime import date

from analytics import research, search
from analytics.config import get_settings
from analytics.db import connect
from dashboard.studio.home import overview


def test_home_counts_only_current_watchlist_and_latest_experiment(monkeypatch, tmp_path):
    monkeypatch.setenv("RW_DATA_DIR", str(tmp_path))
    settings = get_settings()
    research.save_creators(settings, True, dict(demo=True, previous=[], refs=["@fixture", "@second"]))
    empty = dict(tracked=2, samples=0, latest=None, experiments=[])
    assert overview(settings, True) == empty
    with connect(settings.demo_db_path):
        pass
    assert overview(settings, True) == empty
    with connect(settings.demo_db_path) as db:
        db.execute(research.SCHEMA)
        db.execute(search.SCHEMA)
        db.execute("""INSERT INTO creator_checks VALUES
            ('@fixture','2026-12-09','one','Fixture','ok'),
            ('@fixture','2026-12-10','one','Fixture','ok'),
            ('@second','2026-12-11',NULL,NULL,'failed'),
            ('@former','2026-12-12','other','Other','ok')""")
        db.execute("""INSERT INTO experiments VALUES
            ('Title','2026-12-09','running','A/B',NULL),
            ('Title','2026-12-10','finished','A/B','Inconclusive')""")
    result = overview(settings, True)
    assert result["samples"] == 1 and result["latest"] == date(2026, 12, 10)
    assert [e["result"] for e in result["experiments"]] == ["Inconclusive"]
