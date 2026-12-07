"""Frozen, descriptive NBA player watchlists from verified season averages only."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import timedelta
from math import isfinite
import unicodedata
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
CATEGORIES = ("pts", "reb", "ast", "stl", "blk")
MIN_GAMES = 5


def _number(x):
    return type(x) in (int, float) and isfinite(x) and x >= 0


def _profile(row):
    if not isinstance(row, dict):
        return None
    name = row.get("name")
    gp = row.get("gp")
    values = tuple(row.get(k) for k in CATEGORIES)
    if not isinstance(name, str) or not name.strip() or len(name) > 90 or not _number(gp):
        return None
    if gp < MIN_GAMES or gp != int(gp) or not all(map(_number, values)):
        return None
    identity = unicodedata.normalize("NFKC", " ".join(name.split())).casefold()
    return identity, (int(gp), values)


def rank_watch(players):
    """Rank against one league pool; exact stat ties receive their average percentile."""
    candidates = {}
    conflicts = set()
    for code, rows in sorted(players.items()):
        for row in rows:
            profile = _profile(row)
            if profile is None:
                continue
            name, values = profile
            key = (code, name)
            prior = candidates.get(key)
            if prior is None:
                candidates[key] = (values, row)
            elif prior[0] != values:
                conflicts.add(key)
    for key in conflicts:
        del candidates[key]
    count = len(candidates)
    out = {code: [] for code in players}
    if count < 2:
        return out
    distributions = [sorted(prof[1][i] for prof, _ in candidates.values()) for i in range(len(CATEGORIES))]
    orders = defaultdict(list)
    for (code, name), ((gp, values), row) in candidates.items():
        percentiles = [
            100 * ((bisect_left(xs, x) + bisect_right(xs, x) - 1) / 2) / (count - 1)
            for xs, x in zip(distributions, values)
        ]
        score = sum(percentiles) / len(percentiles)
        orders[code].append((score, gp, name, row))
    for code, items in orders.items():
        top = sorted(items, key=lambda x: (-x[0], -x[1], x[2]))[:3]
        out[code] = [{**row, "watch_score": round(score, 1)} for score, _, _, row in top]
    return out


def watch_day(observed):
    """The watch day rolls over at 6 a.m. Central, including DST transitions."""
    return (observed.astimezone(CT) - timedelta(hours=6)).date().isoformat()


def freeze_daily_watch(previous, fresh_players, observed, expected):
    """Return previous dated output until first verified league-wide fetch for a new CT day."""
    stamp = watch_day(observed)
    previous = previous if isinstance(previous, dict) else None
    old_date = previous.get("date") if previous else None
    if isinstance(old_date, str) and old_date >= stamp:
        return previous
    if not isinstance(fresh_players, dict) or set(fresh_players) != set(expected):
        return previous
    if any(not isinstance(rows, list) or not rows for rows in fresh_players.values()):
        return previous  # A partial provider response is not a new league baseline.
    return {"date": stamp, "asof": observed.isoformat(), "teams": rank_watch(fresh_players)}
