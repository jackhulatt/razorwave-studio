"""Compare editorial ideas with the channel's own public uploads and reported queries."""

import re
from statistics import median

from analytics.classify import FORMAT_LABELS, video_format
from analytics.search import normalise

# Treat series names and game names as context, never as topic evidence.
GENERIC = set(
    """world of warships wows the a an for how to play guide guides idiot idiots s tier list
review build best ship ships is was it worth actually video stream gameplay tips and in on or""".split()
)


def topic(text):
    return " ".join(w for w in normalise(text).split() if w not in GENERIC)


def contains(text, subject):
    return bool(subject) and f" {subject} " in f" {topic(text)} "


def format_for(item):
    tags = set(item["tags"])
    if "Short" in tags:
        return "short", "short"
    if tags & {"Challenge", "Funny Idea"}:
        return "experiment", "live" if "Stream" in tags else "long"
    if "Stream" in tags:
        return "stream", "live"
    fmt = video_format(item["title"], "long")
    if fmt == "other":
        if "Tier List" in tags:
            fmt = "tier_list"
        elif "Ship Guide" in tags:
            fmt = "idiots_guide"
    return fmt, "long"


def rank_ideas(items, videos, terms):
    ranked, experiments = [], []
    complete = [v for v in videos if v["hours"] is not None and v["game"] == "wows"]
    for item in items:
        if item["published"] or item["archive"] or item["status"] != "Idea":
            continue
        fmt, kind = format_for(item)
        pool = [v for v in complete if v["kind"] == kind]
        peers = [v for v in pool if v["code"] == fmt]
        subject = topic(item["title"])
        matches = [t for t in terms if contains(t["term"], subject) and t["views"]]
        covered = [v for v in videos if contains(v["title"], subject)]
        typical = median(v["hours"] for v in peers) if peers else None
        baseline = median(v["hours"] for v in pool) if pool else None
        row = dict(
            title=item["title"],
            url=item["url"],
            format=FORMAT_LABELS[fmt],
            typical=typical,
            sample=len(peers),
            baseline=baseline,
            matches=matches,
            covered=[v["id"] for v in covered],
            kind=kind,
            score=None,
        )
        if fmt in ("other", "experiment") or len(peers) < 3 or not baseline:
            experiments.append(row)
            continue
        # A median performance earns 25/50, twice the median earns 50/50.
        signals = {
            "Format": round(25 * min(2, typical / baseline)),
            "Coverage": 0 if covered or not subject else 15,
        }
        if terms:
            signals["Search"] = round(
                35 * sum(t["views"] for t in matches) / max(1, sum(t["views"] or 0 for t in terms))
            )
        row.update(signals=signals, score=sum(signals.values()), possible=100 if terms else 65)
        ranked.append(row)
    return sorted(ranked, key=lambda r: -r["score"]), experiments


def pitches(items, videos, terms, ideas):
    """Find uncovered queries and build comparison pitches from proven guides."""
    existing = [v["title"] for v in videos] + [i["title"] for i in items]
    seen = set()
    results = []
    for t in terms:
        subject = topic(t["term"])
        if (
            not t["views"]
            or len(subject) < 3
            or subject in seen
            or any(contains(title, subject) for title in existing)
        ):
            continue
        seen.add(subject)
        results.append(
            dict(
                title=f"Answer the search «{t['term']}»",
                source="Search gap",
                reason=f"{t['views']} channel views from this query in the latest reported week. "
                "No matching title in the library or planner. Check the search intent first.",
                ids=[],
            )
        )
        if len(results) >= 4:
            break
    winners = []
    for v in sorted(ideas, key=lambda v: -v["ratio"]):
        if v["code"] != "idiots_guide" or v["action"] != "Follow-up" or v["game"] != "wows":
            continue
        match = re.match(r"^(.{2,40}?)\s+[-–—|:]\s+(?:an? )?idiot['’]?s guide", v["title"], re.I)
        if match and topic(match[1]) and not any(topic(name) == topic(match[1]) for name, _ in winners):
            winners.append((match[1], v))
    angles = [
        (
            "which punishes a bad push harder?",
            "Compare one overextended push per ship and the escape options.",
        ),
        (
            "same map, different opening",
            "Use two replays on the same map. Pause at the first decision and explain why the routes differ.",
        ),
        (
            "would I still pick the same ship?",
            "Revisit the verdicts with one win and one loss. Name the player each ship suits.",
        ),
    ]
    if len(winners) >= 2:
        name, first = winners[0]
        for (other, second), (angle, outline) in zip(winners[1:4], angles, strict=False):
            if any(contains(title, topic(name)) and contains(title, topic(other)) for title in existing):
                continue
            results.append(
                dict(
                    title=f"{name} vs {other} — {angle}",
                    source="Guide comparison",
                    reason=f"The two guides earned {first['ratio']:.1f}× and {second['ratio']:.1f}× "
                    f"their peer medians. {outline}",
                    ids=[first["id"], second["id"]],
                )
            )
    return results


def analyse(data, items):
    terms = data["reports"]["terms"]
    ranked, experiments = rank_ideas(items, data["videos"], terms)
    return dict(
        ranked=ranked, experiments=experiments, pitches=pitches(items, data["videos"], terms, data["ideas"])
    )
