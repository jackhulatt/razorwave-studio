"""Deterministic Studio findings. Every comparison carries the values used for its median."""

import hashlib
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median

from analytics.brief import FIRST_DAYS, briefing
from analytics.db import connect
from dashboard.studio.formats import read_formats, studio_database
from dashboard.studio.reports import rows

# Metric, unit, report, possible confounder, next check.
RULES = {
    "pace": (
        "Early watch time",
        "h",
        "formats",
        "Launch timing and notifications can shift the first few days.",
        "Compare the launch curve again in three days.",
    ),
    "launch": (
        "Launch watch time",
        "h",
        "formats",
        "Topic demand and video length both affect watch hours.",
        "Compare reach and retention before choosing a follow-up.",
    ),
    "ctr": (
        "Packaging CTR",
        "%",
        "reach",
        "Traffic mix can move CTR even with the same thumbnail.",
        "Check impressions by source before testing one title or thumbnail change.",
    ),
    "hook": (
        "Retention near 30 seconds",
        "%",
        "retention",
        "Audience mix or an unusually long intro may explain the gap.",
        "Watch the first 30 seconds beside a peer and time the first payoff.",
    ),
    "depth": (
        "Average percentage viewed",
        "%",
        "retention",
        "Shorter videos can have higher completion.",
        "Compare the middle of the retention curves for similar runtimes.",
    ),
    "return": (
        "Production return",
        "watch h / work h",
        "formats",
        "Missing editing or research time can skew the comparison.",
        "Verify production hours in Catalogue before reallocating time.",
    ),
    "subs": (
        "Subscriber conversion",
        "gained / 1k views",
        "engagement",
        "Existing subscribers have less opportunity to convert.",
        "Compare new audience mix and the timing of the subscription prompt.",
    ),
    "likes": (
        "Like rate",
        "likes / 1k views",
        "engagement",
        "Returning viewers may be more inclined to like.",
        "Check the audience mix and where you asked for feedback.",
    ),
    "comments": (
        "Comment rate",
        "comments / 1k views",
        "engagement",
        "A debate or creator replies can inflate comment counts.",
        "Read a sample of threads before repeating a discussion prompt.",
    ),
    "shares": (
        "Share rate",
        "shares / 1k views",
        "engagement",
        "A single community can concentrate sharing.",
        "Check referrals and identify reusable clips or reference material.",
    ),
    "format": (
        "Format watch time",
        "h",
        "formats",
        "Update cycles and ship popularity may differ between formats.",
        "Compare production time and test one more upload before changing the schedule.",
    ),
    "search": (
        "Search views",
        "views",
        "search",
        "Updates, seasonal interest and ranked query limits can move the sample.",
        "Check the query against current guides and revisit after the next ranked week.",
    ),
    "evergreen": (
        "Back catalogue watch time",
        "h",
        "videos",
        "A patch, holiday or referral may have temporarily changed demand.",
        "Check traffic sources and whether the guide is still accurate.",
    ),
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def finding(rule, subject, title, sample, peers, group, end, today):
    """Rows are [source label, observed value, optional video ID]."""
    if not sample or not peers:
        return None
    current, base = (median(r[1] for r in part) for part in (sample, peers))
    if base <= 0:
        return None
    gap = current - base
    points = {"hook": 8, "depth": 8, "ctr": 1.5}.get(rule)
    if points:
        if abs(gap) < points:
            return None
    elif 0.6 < current / base < 1.5:
        return None
    higher = gap > 0
    name, unit, report, caveat, action = RULES[rule]
    confidence = "Moderate" if len(peers) >= 8 and (rule != "format" or len(sample) >= 5) else "Limited"
    return dict(
        key=digest([rule, subject, higher]),
        rule=rule,
        name=name,
        title=title,
        higher=higher,
        sample=sample,
        peers=peers,
        group=group,
        current=current,
        base=base,
        unit=unit,
        threshold=f"At least {points} percentage points apart"
        if points
        else "At least 1.5× or at most 0.6× the comparison",
        confidence=confidence,
        report=report,
        caveat=caveat,
        action=action,
        end=end.isoformat(),
        review=(today + timedelta(days=3 if rule == "pace" else 7)).isoformat(),
    )


def source(v, value, rule=None):
    label = f"{v['date']} · {v['title']}"
    if rule in ("likes", "comments", "shares", "subs"):
        views = v["views28"]
        label += f" · {round(value * views / 1000):,} from {views:,} views"
    if rule == "return":
        label += f" · {v['hours']:.3f} watch h / {v['effort']} work h"
    return [label, value, v["id"]]


def measurements(v, extra, today):
    out = {"launch": v["hours"]}
    if v["effort"] and v["effort"] > 0:
        out["return"] = v["efficiency"]
    stamp = extra.get("imported")
    if (
        stamp
        and 0 <= (today - stamp).days <= 35
        and (extra["impressions"] or 0) >= 1000
        and extra["ctr"] is not None
        and 0 <= extra["ctr"] <= 100
    ):
        out["ctr"] = extra["ctr"]
    views = v["views28"]
    if not views or views < 500:
        return out
    if v["hook"] is not None:
        out["hook"] = 100 * v["hook"]
    if v["viewed28"] is not None:
        out["depth"] = v["viewed28"]
    # A first-month denominator must belong entirely to one counting regime.
    start = date.fromisoformat(v["date"])
    if start < date(2026, 8, 27) <= start + timedelta(days=27):
        return out
    for name, count in {
        "subs": v["gained28"],
        **{k: extra.get(k) for k in ("likes", "comments", "shares")},
    }.items():
        if count is not None and count >= 0:
            out[name] = 1000 * count / views
    return out


def upload_rules(con, data, end, today):
    videos = {v["id"]: v for v in data["videos"]}
    extra = {
        r["video_id"]: r
        for r in rows(
            con,
            """
        SELECT v.video_id, r.ctr, r.impressions, r.imported_at::DATE AS imported,
            CASE WHEN count(d.likes)=28 THEN sum(d.likes) END AS likes,
            CASE WHEN count(d.comments)=28 THEN sum(d.comments) END AS comments,
            CASE WHEN count(d.shares)=28 THEN sum(d.shares) END AS shares
        FROM videos v LEFT JOIN video_reach r USING(video_id)
        LEFT JOIN video_daily d ON d.video_id=v.video_id
          AND d.day BETWEEN v.published_at::DATE AND v.published_at::DATE+27
        WHERE v.privacy='public' GROUP BY ALL""",
        )
    }
    groups = defaultdict(list)
    metrics = {}
    for v in videos.values():
        age = (end - date.fromisoformat(v["date"])).days
        if not v["game"] or not v["kind"] or v["code"] in (None, "", "other") or age >= 365:
            continue
        groups[v["game"], v["kind"], v["code"]].append(v)
        if v["hours"] is not None:
            metrics[v["id"]] = measurements(v, extra.get(v["id"], {}), today)

    for (game, kind, code), group in groups.items():
        complete = [v for v in group if v["id"] in metrics]
        label = f"{game} · {kind} · {group[0]['format']}"
        for v in group:
            age = (end - date.fromisoformat(v["date"])).days + 1
            if age > 120:
                continue
            others = [p for p in complete if p is not v]
            if len(others) < 3:
                continue
            if 3 <= age < 28:
                totals = {
                    i: h
                    for i, n, h in con.execute(
                        FIRST_DAYS, [[v["id"], *[p["id"] for p in others]], age]
                    ).fetchall()
                    if n == age
                }
                peers = [source(p, totals[p["id"]]) for p in others if p["id"] in totals]
                if v["id"] in totals and len(peers) >= 3:
                    yield finding(
                        "pace",
                        v["id"],
                        v["title"],
                        [source(v, totals[v["id"]])],
                        peers,
                        f"{label} · first {age} days",
                        end,
                        today,
                    )
            for rule, value in metrics.get(v["id"], {}).items():
                matched = []
                for p in others:
                    m = metrics[p["id"]].get(rule)
                    if m is None:
                        continue
                    if rule in ("likes", "comments", "shares", "subs") and (p["date"] < "2026-08-27") != (
                        v["date"] < "2026-08-27"
                    ):
                        continue
                    if (
                        rule == "ctr"
                        and abs((date.fromisoformat(p["date"]) - date.fromisoformat(v["date"])).days) > 60
                    ):
                        continue
                    matched.append(source(p, m, rule))
                if len(matched) < 3:
                    continue
                if (
                    rule in ("likes", "comments", "shares", "subs")
                    and max(value, median(x[1] for x in matched)) * v["views28"] / 1000 < 5
                ):
                    continue
                window = {"hook": "lifetime curve", "ctr": "lifetime reach · uploads within 60 days"}.get(
                    rule, "first 28 days"
                )
                sample = source(v, value, rule)
                if rule == "ctr":
                    for row in [sample, *matched]:
                        reach = extra[row[2]]
                        row[0] += f" · {reach['impressions']:,} impressions · imported {reach['imported']}"
                yield finding(rule, v["id"], v["title"], [sample], matched, f"{label} · {window}", end, today)
        other = [
            p
            for (g, k, c), items in groups.items()
            if g == game and k == kind and c != code
            for p in items
            if p["id"] in metrics
        ]
        if len(complete) >= 3 and len(other) >= 5:
            yield finding(
                "format",
                [game, kind, code],
                label,
                [source(p, p["hours"]) for p in complete],
                [source(p, p["hours"]) for p in other],
                f"Other {game} {kind} formats · first 28 days · last year",
                end,
                today,
            )


def trend_rules(con, data, end, today):
    videos = {v["id"]: v for v in data["videos"] if (end - date.fromisoformat(v["date"])).days >= 90}

    def period(last, n, value, vid=None):
        return [[f"{last - timedelta(days=n - 1)} – {last}", value, vid]]

    for vid, before, now in con.execute(
        """
        SELECT video_id, sum(minutes_watched) FILTER(day<=?::DATE-28)/60,
            sum(minutes_watched) FILTER(day>?::DATE-28)/60
        FROM video_daily WHERE day BETWEEN ?::DATE-55 AND ?
        GROUP BY video_id HAVING count(minutes_watched)=56""",
        [end] * 4,
    ).fetchall():
        if vid in videos and min(before, now) >= 1 and abs(now - before) >= 5:
            yield finding(
                "evergreen",
                vid,
                videos[vid]["title"],
                period(end, 28, now, vid),
                period(end - timedelta(days=28), 28, before, vid),
                "Same upload · consecutive 28-day totals",
                end,
                today,
            )
    last = con.execute(
        """SELECT max(last_day) FROM search_windows WHERE origin='analytics'
        AND scope='' AND last_day-first_day=6 AND last_day<=?""",
        [end],
    ).fetchone()[0]
    if not last or (today - last).days > 14:
        return
    prior = last - timedelta(days=7)
    if prior - timedelta(days=6) < date(2026, 8, 27) <= last:
        return
    terms = con.execute(
        """SELECT normalised, max(term),sum(views) FILTER(last_day=?),
        sum(views) FILTER(last_day=?) FROM search_rows JOIN search_windows
        USING(origin,scope,first_day,last_day)
        WHERE origin='analytics' AND scope='' AND source='YT_SEARCH' AND normalised<>''
          AND last_day IN (?,?) AND last_day-first_day=6 AND views IS NOT NULL
        GROUP BY normalised""",
        [prior, last, prior, last],
    ).fetchall()
    for key, title, before, now in terms:
        if before and now and min(before, now) >= 10 and abs(now - before) >= 20:
            yield finding(
                "search",
                key,
                title,
                period(last, 7, now),
                period(prior, 7, before),
                "Same reported channel query · consecutive weeks",
                end,
                today,
            )


def generate(settings, demo):
    path = studio_database(settings, demo)
    if not path.is_file():
        return None, []
    today = datetime.now(UTC).date()
    with connect(path, read_only=True, lock_timeout_s=4) as con:
        if not con.execute("SELECT 1 FROM channel_daily WHERE day<current_date LIMIT 1").fetchone():
            return None, []
        data = briefing(con, demo, read_formats(settings, demo))
        end = date.fromisoformat(data["end"])
        found = [
            item for rules in (upload_rules, trend_rules) for item in rules(con, data, end, today) if item
        ]
    for item in found:
        item["version"] = digest({k: v for k, v in item.items() if k != "review"})
    found.sort(
        key=lambda r: (
            r["rule"] != "pace",
            r["confidence"] == "Limited",
            -abs(r["current"] / r["base"] - 1),
            r["key"],
        )
    )
    return data["end"], found
