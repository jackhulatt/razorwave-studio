"""Editorial comparisons. Keep channel search, public views and historical hours distinct."""

import json
import tomllib
from pathlib import Path

from .search import normalise, ship_matcher

# Historical acquisition routes, irrespective of current availability.
ROUTES = {
    "Research Bureau": (
        "Ocean|Irresistible|Slava|Ohio|Sicilia|Brennus|Hull|Gibraltar|Sevastopol|Colbert|"
        "Druid|Vampire II|Illinois|Siegfried|Van Speijk|Hector|Paolo Emilio"
    ),
    "Steel": (
        "Svea|Shikishima|Ragnar|Mecklenburg|Stalingrad|Bourgogne|Incomparable|Austin|Gato|"
        "Z-42|Plymouth|Franklin D. Roosevelt|Komissar|Ruggiero di Lauria|Shinano|Incheon|"
        "Prins van Oranje|Hawaii|Bremen|Somers"
    ),
    "Coal": (
        "Brisbane|Marceau|Yoshino|Salem|Moskva|Napoli|Thunderer|Tromp|Malta|Hayate|"
        "Kearsarge|Forrest Sherman|Grosser Kurfürst|Khabarovsk|Smolensk|Max Immelmann|"
        "Álvaro de Bazán|U-4501|Black|Neustrashimy|Pommern|Ägir|Azuma|Iwami|Groningen|"
        "Tulsa|Carnot|Marco Polo|Flint|Lazo|Duke of York|Yūbari|Aigle|Błyskawica"
    ),
}
CATEGORY = {normalise(s): k for k, v in ROUTES.items() for s in v.split("|")}
FLEET = """
SELECT replace(name,chr(160),' ') AS ship, tier, type AS class, ship_id,
 CASE WHEN price_credit>0 AND NOT is_special AND NOT is_premium THEN 'Tech tree'
 WHEN is_premium THEN 'Premium' ELSE 'Other / unknown' END AS route
FROM wg_ships WHERE name IS NOT NULL AND name NOT LIKE '[%' AND tier BETWEEN 1 AND 11
ORDER BY ship, ship_id
"""
PERIODS = (30, 90, 365)
HISTORY = (
    """
WITH daily AS (
 SELECT v.video_id,v.title,v.duration_s,
 day-timezone('America/Los_Angeles',published_at AT TIME ZONE 'UTC')::DATE AS age,
 d.minutes_watched,d.views
 FROM videos v LEFT JOIN video_daily d USING(video_id)
 WHERE v.format='idiots_guide' AND v.game='wows' AND v.privacy='public' AND v.content_type='long'
)
SELECT title,duration_s,round(max(t.minutes_watched)/60,1) AS search_hours,
"""
    + ", ".join(
        f"CASE WHEN count(d.{metric}) FILTER(age BETWEEN 0 AND {n - 1})={n} "
        f"THEN round(sum(d.{metric}) FILTER(age BETWEEN 0 AND {n - 1})/{divisor},1) END AS {label}_{n}"
        for n in PERIODS
        for metric, divisor, label in (("minutes_watched", 60, "hours"), ("views", 1, "views"))
    )
    + """
 FROM daily d LEFT JOIN video_traffic t ON d.video_id=t.video_id AND t.source='YT_SEARCH'
 GROUP BY d.video_id,title,duration_s ORDER BY hours_90 DESC NULLS LAST
"""
)


def fleet(rows, folder: Path):
    rows = rows.copy()
    cache = folder / "owned_cache.json"
    manual = folder / "owned.toml"
    rows["owned"] = None
    if cache.exists():
        owned = json.loads(cache.read_text(encoding="utf-8"))["ids"]
        rows["owned"] = rows.ship_id.isin(owned)
    if manual.exists():
        overrides = tomllib.loads(manual.read_text(encoding="utf-8-sig"))
        for key, value in (("add", True), ("remove", False)):
            rows.loc[rows.ship.map(normalise).isin(map(normalise, overrides.get(key, []))), "owned"] = value
    rows = rows.sort_values("owned", ascending=False, kind="stable").drop_duplicates("ship").copy()
    rows["route"] = rows.ship.map(normalise).map(CATEGORY).fillna(rows.route)
    return rows.drop(columns="ship_id")


def annotate(ships, history, terms):
    names = {normalise(s): s for s in ships.ship}
    match = ship_matcher(ships.ship)

    def identify(text):
        key = normalise(text)
        return names.get(key) or names.get(normalise(match(text) or ""))

    history = history.copy()
    history["ship"] = history.title.map(lambda s: identify(s.split(" – ")[0].split(" - ")[0]))
    history = history.merge(ships[["ship", "route", "class", "tier"]], on="ship", how="left")
    terms = terms.copy()
    terms["ship"] = terms.term.map(identify)
    totals = terms.groupby("ship").views.sum(min_count=1)
    ships = ships.assign(covered=ships.ship.isin(history.ship), search_views=ships.ship.map(totals))
    return ships, history, terms


def rank(ships, checks, videos, days, today):
    """Require multiple creators and usable public counts before suggesting a gap."""
    frame = ships.merge(checks, on="ship", how="left")
    videos = videos.merge(checks, on="ship")
    age = (videos.checked - videos.published).dt.days
    window = videos[age.between(0, days - 1)]
    recent = window[~window.extra & window.views.notna()]
    stats = recent.groupby("ship").agg(
        sample=("views", "count"), creators=("creator", "nunique"), typical=("views", "median")
    )
    stats["guides"] = window.groupby("ship").guide.sum()
    frame = frame.join(stats, on="ship")
    frame = frame.join(videos[videos.guide].groupby("ship").published.max().rename("last_guide"), on="ship")
    frame["status"] = "Unchecked"
    frame.loc[frame.checked.notna(), "status"] = "Thin sample"
    frame.loc[frame.checked.notna() & frame.guide_checked.isna(), "status"] = "Guide check pending"
    stale = (today - frame.checked).dt.days > 7
    frame.loc[stale, "status"] = "Stale"
    eligible = (frame["sample"] >= 5) & (frame.creators >= 3) & ~stale & frame.guide_checked.eq(frame.checked)
    frame.loc[eligible, "status"] = "Compared"
    frame.loc[eligible & (frame.guides <= 1), "status"] = "Few guides"
    frame["priority"] = (frame.typical / (1 + frame.guides)).where(eligible).round(1)
    frame["rising"] = False
    if days >= 90:
        # An observed audience signal despite shorter exposure. Never extrapolate rates.
        for low, high, key in [(0, 29, "recent"), (30, 89, "earlier")]:
            group = videos[age.between(low, high) & ~videos.extra].groupby("ship").views
            frame[key] = frame.ship.map(group.median().where(group.count() >= 3))
        frame["rising"] = eligible & (frame.recent > frame.earlier * 1.25) & (frame.earlier > 0)
        frame = frame.drop(columns=["recent", "earlier"])
    return frame.sort_values(
        ["priority", "search_views", "typical", "ship"], ascending=[False, False, False, True]
    )
