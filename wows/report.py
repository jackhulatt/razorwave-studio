"""Plain-text output: ship stat cards and session diffs."""

from __future__ import annotations

import json
import math
import textwrap

import pandas as pd

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X", 11: "★"}


NATIONS = {"usa": "USA", "uk": "UK", "ussr": "USSR", "pan_asia": "Pan-Asian", "pan_america": "Pan-American",
           "netherlands": "Dutch", "commonwealth": "Commonwealth", "europe": "European", "japan": "Japanese",
           "germany": "German", "france": "French", "italy": "Italian", "spain": "Spanish"}


def _ok(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _f(v, fmt: str = "{:,.0f}", suffix: str = "") -> str:
    return (fmt.format(v) + suffix) if _ok(v) else "–"


def find_ships(con, query: str) -> pd.DataFrame:
    """Exact (accent/case-insensitive) name match first, then substring matches."""
    q = query.strip().lower()
    sql = """SELECT s.*, p.* EXCLUDE (ship_id, fetched_at)
             FROM wg_ships s LEFT JOIN wg_ship_profiles p USING (ship_id)
             WHERE {cond} ORDER BY s.tier DESC, s.name"""
    norm = "lower(strip_accents(s.name))"
    exact = con.execute(sql.format(cond=f"{norm} = strip_accents(?)"), [q]).df()
    if not exact.empty:
        return exact
    return con.execute(sql.format(cond=f"{norm} LIKE '%' || strip_accents(?) || '%'"), [q]).df()


def ship_card(ship: pd.Series, my_stats: pd.Series | None = None) -> str:
    s = ship
    flags = [x for x, on in [("premium", s.get("is_premium")), ("special", s.get("is_special"))]
             if on is True]
    tier = ROMAN.get(int(s["tier"]), str(s["tier"])) if _ok(s.get("tier")) else "?"
    nation = NATIONS.get(s.get("nation"), str(s.get("nation") or "").replace("_", " ").title())
    head = f"{s['name'].upper()}  ·  Tier {tier} {nation} {s.get('type') or ''}"
    if flags:
        head += f"  ({', '.join(flags)})"
    lines = [head, "=" * len(head)]
    if _ok(s.get("battle_tier_min")):
        lines.append(f"Matchmaking: tiers {int(s['battle_tier_min'])}–{int(s['battle_tier_max'])}")
    if _ok(s.get("price_credit")) and s["price_credit"]:
        lines.append(f"Price: {_f(s['price_credit'])} credits")
    elif _ok(s.get("price_gold")) and s["price_gold"]:
        lines.append(f"Price: {_f(s['price_gold'])} doubloons")

    lines += ["", "SURVIVABILITY & HANDLING",
              f"  HP {_f(s.get('health'))}   ·   speed {_f(s.get('max_speed_kn'), '{:g}', ' kn')}"
              f"   ·   rudder {_f(s.get('rudder_time_s'), '{:g}', ' s')}"
              f"   ·   turning circle {_f(s.get('turning_radius_m'), '{:,.0f}', ' m')}",
              f"  Detected at {_f(s.get('detect_ship_km'), '{:g}', ' km')} by ships, "
              f"{_f(s.get('detect_plane_km'), '{:g}', ' km')} by planes"]

    if _ok(s.get("main_battery")):
        lines += ["", "MAIN BATTERY",
                  f"  {s['main_battery']}",
                  f"  Reload {_f(s.get('main_reload_s'), '{:g}', ' s')}   ·   range "
                  f"{_f(s.get('main_range_km'), '{:g}', ' km')}   ·   180° turn "
                  f"{_f(s.get('main_traverse_s'), '{:g}', ' s')}   ·   shell velocity "
                  f"{_f(s.get('shell_velocity'), '{:,.0f}', ' m/s')}",
                  f"  HE {_f(s.get('he_damage'))} (fire {_f(s.get('he_fire_pct'), '{:g}', '%')})"
                  f"   ·   AP {_f(s.get('ap_damage'))}"]
    if _ok(s.get("torp_launchers")):
        lines += ["", "TORPEDOES",
                  f"  {s['torp_launchers']}",
                  f"  Reload {_f(s.get('torp_reload_s'), '{:g}', ' s')}   ·   range "
                  f"{_f(s.get('torp_range_km'), '{:g}', ' km')}   ·   speed "
                  f"{_f(s.get('torp_speed_kn'), '{:g}', ' kn')}   ·   damage {_f(s.get('torp_damage'))}"
                  f"   ·   seen at {_f(s.get('torp_detect_km'), '{:g}', ' km')}"]
    extras = []
    if _ok(s.get("secondary_range_km")):
        extras.append(f"secondaries {s['secondary_range_km']:g} km")
    if _ok(s.get("aa_defense")):
        extras.append(f"AA rating {int(s['aa_defense'])}/100")
    raw = json.loads(s["raw_json"]) if _ok(s.get("raw_json")) else {}
    planes = [k.replace("_", " ") for k in ("fighters", "torpedo_bomber", "dive_bomber") if raw.get(k)]
    if planes:
        extras.append("aircraft: " + ", ".join(planes))
    if raw.get("submarine_battery"):
        extras.append("submarine (battery/sonar data in raw_json)")
    if extras:
        lines += ["", "OTHER", "  " + "   ·   ".join(extras)]

    if _ok(s.get("description")):
        lines += ["", *textwrap.wrap(str(s["description"]), 100)]

    if my_stats is not None and my_stats.get("battles", 0) > 0:
        b = my_stats["battles"]
        lines += ["", f"RAZORWAVE IN THIS SHIP (random battles, as of {my_stats['snapshot_at']:%d %b %Y})",
                  f"  {int(b)} battles · {100 * my_stats['wins'] / b:.1f}% WR · "
                  f"{my_stats['damage_dealt'] / b:,.0f} avg dmg · {my_stats['frags'] / b:.2f} kills · "
                  f"{100 * my_stats['survived_battles'] / b:.0f}% survived · "
                  f"best {my_stats['max_damage']:,} dmg"]
    lines += ["", "Stats are the default (stock) profile from the Wargaming API; upgrades, captain skills "
                  "and signals change them in game."]
    return "\n".join(lines)


def _vs(sess, life, fmt: str) -> str:
    if not _ok(life):
        return f"{fmt.format(sess)} (new)"
    return f"{fmt.format(sess)} vs {fmt.format(life)}"


def session_report(diff: pd.DataFrame, totals: dict, info: dict) -> str:
    title = f"Session {info['session_id']}" + (f" – {info['label']}" if info.get("label") else "")
    lines = [title, "=" * len(title),
             f"{info['start_snapshot_at']:%Y-%m-%d %H:%M} → {info['end_snapshot_at']:%H:%M} UTC"]
    if _ok(info.get("stats_updated_at")):
        lines.append(f"Wargaming last refreshed stats at {info['stats_updated_at']:%H:%M} UTC")
    if diff.empty:
        lines += ["", "No new random battles found. Wargaming can lag behind the game: wait a few minutes "
                      "and run `session-end` again (only random battles are counted)."]
        return "\n".join(lines)
    lines += ["", "Session vs lifetime (before this session) on each ship:", ""]
    hdr = f"{'Ship':<22}{'Btl':>4}  {'Win rate':<18}{'Avg damage':<22}{'Kills/btl':<16}{'Survived':<14}"
    lines += [hdr, "-" * len(hdr)]
    for r in diff.itertuples():
        lines.append(f"{str(r.name)[:21]:<22}{r.battles:>4}  "
                     f"{_vs(r.sess_wr, r.life_wr, '{:.0f}%'):<18}"
                     f"{_vs(r.sess_dmg, r.life_dmg, '{:,.0f}'):<22}"
                     f"{_vs(r.sess_kills, r.life_kills, '{:.2f}'):<16}"
                     f"{_vs(r.sess_surv, r.life_surv, '{:.0f}%'):<14}")
    t = totals
    lines += ["-" * len(hdr),
              f"{'TOTAL':<22}{t['battles']:>4}  {_vs(t['sess_wr'], t['life_wr'], '{:.0f}%'):<18}"
              f"{_vs(t['sess_dmg'], t['life_dmg'], '{:,.0f}'):<22}"
              f"{_vs(t['sess_kills'], t['life_kills'], '{:.2f}'):<16}"
              f"{_vs(t['sess_surv'], t['life_surv'], '{:.0f}%'):<14}"]
    if _ok(t.get("life_dmg")) and t["life_dmg"]:
        pct = 100 * (t["sess_dmg"] / t["life_dmg"] - 1)
        lines += ["", f"Damage {pct:+.0f}% vs what your lifetime averages on these ships predict; "
                      f"{t['wins']}/{t['battles']} wins."]
    return "\n".join(lines)
