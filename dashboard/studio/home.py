"""Small Home read model. Avoid loading the full public video sample on each visit."""

from analytics.db import connect
from analytics.research import tracked
from dashboard.studio.formats import studio_database
from dashboard.studio.research import rows


def overview(settings, demo):
    refs = tracked(settings, demo)
    out = dict(tracked=len(refs), samples=0, latest=None, experiments=[])
    path = studio_database(settings, demo)
    if not path.is_file():
        return out
    with connect(path, read_only=True, lock_timeout_s=4) as con:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        if refs and "creator_checks" in tables:
            out["samples"], out["latest"] = con.execute(
                """SELECT count(DISTINCT ref), max(checked) FROM creator_checks
                   WHERE status='ok' AND ref IN (SELECT unnest(?))""",
                [refs],
            ).fetchone()
        if "experiments" in tables:
            out["experiments"] = rows(
                con,
                """SELECT name, recorded, status, variants, result FROM experiments
                   QUALIFY row_number() OVER (PARTITION BY name ORDER BY recorded DESC)=1
                   ORDER BY recorded DESC, name LIMIT 5""",
            )
    return out
