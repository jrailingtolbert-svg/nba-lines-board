"""ESPN regular-season records and season player averages for PULSE's read-only team pages."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import json
import math
import re

from sources import ET, canon, team
from team_watch import freeze_daily_watch, watch_day

SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
PLAYER_FEED = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/statistics/byathlete"
STANDINGS = "https://www.espn.com/nba/standings"
CLUBS = {
    "ATL": (1, "Atlanta Hawks"), "BOS": (2, "Boston Celtics"),
    "NOP": (3, "New Orleans Pelicans"), "CHI": (4, "Chicago Bulls"),
    "CLE": (5, "Cleveland Cavaliers"), "DAL": (6, "Dallas Mavericks"),
    "DEN": (7, "Denver Nuggets"), "DET": (8, "Detroit Pistons"),
    "GSW": (9, "Golden State Warriors"), "HOU": (10, "Houston Rockets"),
    "IND": (11, "Indiana Pacers"), "LAC": (12, "LA Clippers"),
    "LAL": (13, "Los Angeles Lakers"), "MIA": (14, "Miami Heat"),
    "MIL": (15, "Milwaukee Bucks"), "MIN": (16, "Minnesota Timberwolves"),
    "BKN": (17, "Brooklyn Nets"), "NYK": (18, "New York Knicks"),
    "ORL": (19, "Orlando Magic"), "PHI": (20, "Philadelphia 76ers"),
    "PHX": (21, "Phoenix Suns"), "POR": (22, "Portland Trail Blazers"),
    "SAC": (23, "Sacramento Kings"), "SAS": (24, "San Antonio Spurs"),
    "OKC": (25, "Oklahoma City Thunder"), "UTA": (26, "Utah Jazz"),
    "WAS": (27, "Washington Wizards"), "TOR": (28, "Toronto Raptors"),
    "MEM": (29, "Memphis Grizzlies"), "CHA": (30, "Charlotte Hornets"),
}
FIELDS = {"gp": "gamesPlayed", "min": "avgMinutes", "pts": "avgPoints", "reb": "avgRebounds",
          "ast": "avgAssists", "stl": "avgSteals", "blk": "avgBlocks", "to": "avgTurnovers",
          "fg_pct": "fieldGoalPct", "three_pct": "threePointFieldGoalPct", "ft_pct": "freeThrowPct"}
CUP_FINAL = re.compile(r"(?:nba cup|in.season tournament)[\W_]*(?:championship|final\b)", re.I)


def _time(value):
    try:
        t = datetime.fromisoformat(value)
        return t if t.utcoffset() is not None else None
    except (TypeError, ValueError):
        return None


def _number(value):
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            n = float(value)
            if math.isfinite(n):
                return n
        except (TypeError, ValueError):
            pass
    return None


def _season_type(value):
    if isinstance(value, dict):
        value = value.get("type", value.get("id"))
    return str(value)


def _score(value):
    if isinstance(value, dict):
        value = value.get("value", value.get("displayValue"))
    n = _number(value)
    return int(n) if n is not None and n.is_integer() and 0 < n < 400 else None


def _club(payload):
    code = canon(payload.get("abbreviation")) or team(payload.get("displayName") or "")
    return code if code in CLUBS else None


def _game(event, season, assume_regular=False):
    """Normalize explicit regular-season final/venue evidence, not implied scores."""
    if not isinstance(event, dict):
        return None
    e_season = event.get("season") or {}
    if str(e_season.get("year")) != str(season):
        return None
    typ = _season_type(event.get("seasonType", e_season.get("type")))
    if typ != "2" and not (typ == "None" and assume_regular):
        return None
    try:
        c = event["competitions"][0]
        status = (event.get("status") or c.get("status") or {}).get("type") or {}
        if status.get("state") != "post" or status.get("completed") is not True:
            return None
        words = " ".join(str(x) for x in (event.get("name"), c.get("type"), c.get("notes"),
                                          c.get("series"), event.get("notes")))
        event_type = c.get("type") or {}
        if CUP_FINAL.search(words) or event_type.get("abbreviation") == "CC" or str(event_type.get("id")) == "39":
            return None
        start = _time(event.get("date"))
        if start is None:
            return None
        rivals = {r["homeAway"]: r for r in c["competitors"]}
        home, away = _club(rivals["home"]["team"]), _club(rivals["away"]["team"])
        hp, ap = _score(rivals["home"].get("score")), _score(rivals["away"].get("score"))
        if not home or not away or home == away or hp is None or ap is None or hp == ap:
            return None
        neutral = c.get("neutralSite")
        venue_known = isinstance(neutral, bool)
        return {"id": str(event["id"]), "date": start.astimezone(ET).date().isoformat(),
                "start": start.isoformat(), "home": home, "away": away, "hp": hp, "ap": ap,
                "neutral": neutral if venue_known else None}
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def _key(g):
    return g["date"] + ":" + g["away"] + "@" + g["home"]


def _team_games(verified_games, now=None):
    if isinstance(verified_games, dict):
        verified_games = verified_games.values()
    seen, ids = set(), set()
    out = defaultdict(list)
    for g in sorted(verified_games, key=lambda x: (x["date"], x.get("start", ""), str(x.get("id", "")))):
        ident = g.get("id")
        if _key(g) in seen or (ident and ident in ids):
            continue
        finish = _time(g.get("start")); seen.add(_key(g))
        if ident:
            ids.add(ident)
        if now is not None and (finish is None or finish >= now):
            continue
        for own, other in (("home", "away"), ("away", "home")):
            pts, opp = (g[k[0] + "p"] for k in (own, other))
            out[g[own]].append({"date": g["date"], "opponent": g[other],
                                "venue": "neutral" if g.get("neutral") is True else
                                own if g.get("neutral") is False else "unknown",
                                "result": "W" if pts > opp else "L", "points": pts,
                                "opponent_points": opp})
    return out


def _buckets(games):
    return {"season": games, "last5": games[-5:],
            "home": [g for g in games if g["venue"] == "home"],
            "away": [g for g in games if g["venue"] == "away"]}


def _records(buckets):
    unknown = any(g["venue"] == "unknown" for g in buckets["season"])
    return {k: None if unknown and k in ("home", "away") else
            {"w": sum(g["result"] == "W" for g in x), "l": sum(g["result"] == "L" for g in x)}
            for k, x in buckets.items()}


def _splits(buckets):
    unknown = any(g["venue"] == "unknown" for g in buckets["season"])
    return {k: None if unknown and k in ("home", "away") else
            {"gp": len(x), "ppg": round(sum(g["points"] for g in x) / len(x), 1) if x else None,
                "opp_ppg": round(sum(g["opponent_points"] for g in x) / len(x), 1) if x else None}
            for k, x in buckets.items()}


def matchup_records(schedule, verified_games, available=None, now=None):
    """Conservatively exclude games on or after the matchup's Eastern date."""
    bins = _team_games(verified_games, now)
    available = set(available) if available is not None else set(bins)
    out = {}
    evidence = verified_games if isinstance(verified_games, dict) else {_key(g): g for g in verified_games}
    for key, g in schedule.items():
        day = key.partition(":")[0]
        try:
            date.fromisoformat(day)
        except ValueError:
            continue
        if key != f'{day}:{g.get("away")}@{g.get("home")}':
            continue
        out[key] = {v: _records(_buckets([x for x in bins[g[v]] if x["date"] < day]))
                    if g.get(v) in available else None for v in ("away", "home")}
        out[key]["neutral_site"] = bool(g.get("neutral_site") is True or
                                        evidence.get(key, {}).get("neutral") is True)
    return out


def verified_headshot_id(athlete):
    ident = str(athlete.get("id", ""))
    href = (athlete.get("headshot") or {}).get("href")
    return ident if (re.fullmatch(r"[1-9][0-9]{0,10}", ident)
                     and href == f"https://a.espncdn.com/i/headshots/nba/players/full/{ident}.png") else None


def parse_players(payload, season):
    requested = payload.get("requestedSeason") or {}
    if str(requested.get("year")) != str(season) or _season_type(requested.get("type")) != "2":
        raise ValueError("ESPN player feed did not confirm requested regular season")
    paging = payload.get("pagination") or {}
    if str(paging.get("pages", 1)) != "1":
        raise ValueError("Incomplete ESPN player page")
    cats = {x["name"]: x["names"] for x in payload.get("categories", [])}
    if not all(n in {s for group in cats.values() for s in group} for n in FIELDS.values()):
        raise ValueError("ESPN player schema missing season stats")
    out = defaultdict(list)
    seen = set()
    for row in payload["athletes"]:
        a = row.get("athlete") or {}
        code = canon(a.get("teamShortName") or "")
        name, ident = a.get("displayName"), a.get("id")
        if code not in CLUBS or not isinstance(name, str) or not name.strip() or not ident or ident in seen:
            continue
        values = {}
        for c in row.get("categories", []):
            labels, nums = cats.get(c.get("name")) or [], c.get("values") or []
            if len(labels) == len(nums):
                values.update(zip(labels, nums))
        if not values:
            continue
        seen.add(ident)
        stats = {}
        for field, key in FIELDS.items():
            n = _number(values.get(key))
            if field.endswith("_pct") and n is not None and not 0 <= n <= 100:
                n = None
            stats[field] = (int(n) if field == "gp" and n.is_integer() else round(n, 1)) if n is not None else None
        pos = a.get("position") or {}
        headshot = verified_headshot_id(a)
        out[code].append({"name": name.strip(), "position": pos.get("abbreviation"),
                          "multi_team": len(a.get("teams") or []) > 1,
                          **({"espn_headshot_id": headshot} if headshot else {}), **stats})
    return {code: sorted(rows, key=lambda p: (-(p["pts"] or 0), p["name"])) for code, rows in out.items()}


def build_team_archive(season, verified_games, available, players, stats_asof, now, schedule_asof, watch=None):
    bins = _team_games(verified_games, now)
    teams = {}
    for code, (_, name) in sorted(CLUBS.items()):
        games = bins[code]
        record = _records(_buckets(games)) if code in available else None
        slug = name.lower().replace(" ", "-")
        teams[code] = {"name": name, "record": record,
                       "splits": _splits(_buckets(games)) if record is not None else None,
                       "recent": list(reversed(games[-5:])) if record is not None else [],
                       "players": players.get(code, []), "stats_status": "available" if players.get(code) else "unavailable",
                       "stats_asof": stats_asof if players.get(code) else None,
                       "watch": (watch or {}).get("teams", {}).get(code, []),
                       "watch_asof": (watch or {}).get("asof"),
                       "watch_date": (watch or {}).get("date"),
                       "source": f"https://www.espn.com/nba/team/stats/_/name/{code.lower()}/{slug}"}
    return {"asof": now.isoformat(), "season": season, "schedule_asof": schedule_asof,
            "standings_source": STANDINGS, "teams": teams}


def _due(v, now, minutes):
    t = _time(v)
    return t is None or now - t >= timedelta(minutes=minutes)


def collect_team_data(schedule, state, now, fetch=None):
    """Return (point-in-time matchup records, all-team page archive); no network if fetch=None."""
    season = now.astimezone(ET).year + (now.astimezone(ET).month >= 7)
    path = state / "team_stats_cache.json"
    try:
        cache = json.loads(path.read_text())
    except (OSError, ValueError):
        cache = {}
    if not isinstance(cache, dict) or cache.get("season") != season:
        cache = {"season": season}
    games = cache.get("games", {})
    available = set(cache.get("available", []))
    pending = {}
    bootstrapped = False
    if fetch is not None:
        cached_at = _time(cache.get("stats_asof"))
        if not cache.get("watch") and cached_at is not None and cached_at <= now and watch_day(cached_at) == watch_day(now):
            watch = freeze_daily_watch(None, cache.get("players"), cached_at, CLUBS)
            if watch is not None:
                cache["watch"] = watch
                bootstrapped = True
        if _due(cache.get("schedule_attempt"), now, 24*60 if len(available)==len(CLUBS) else 6*60):
            pending.update({f"team:{code}": f"{SITE}/teams/{ident}/schedule?season={season}&seasontype=2"
                            for code,(ident,_) in CLUBS.items()})
            cache["schedule_attempt"] = now.isoformat()
        if _due(cache.get("score_attempt"), now, 28):
            for delay in (0, 1):
                day = now.astimezone(ET).date() - timedelta(days=delay)
                pending[f"score:{day.isoformat()}"] = f"{SITE}/scoreboard?dates={day:%Y%m%d}"
            cache["score_attempt"] = now.isoformat()
        current_watch = (cache.get("watch") or {}).get("date") == watch_day(now)
        prior_attempt = _time(cache.get("player_attempt"))
        first_attempt_in_period = prior_attempt is None or watch_day(prior_attempt) != watch_day(now)
        if ((not current_watch and first_attempt_in_period) or
                _due(cache.get("player_attempt"), now, 6*60 if current_watch and cache.get("players") else 60)):
            pending["players"] = f"{PLAYER_FEED}?season={season}&seasontype=2&limit=1000"
            cache["player_attempt"] = now.isoformat()
    def read(url):
        data = fetch(url)
        return json.loads(data) if not isinstance(data, dict) else data
    if pending:
        with ThreadPoolExecutor(max_workers=12) as pool:
            jobs = {key: pool.submit(read,url) for key,url in pending.items()}
            for key, job in jobs.items():
                try:
                    payload = job.result()
                    if key == "players":
                        p = parse_players(payload, season)
                        if p:
                            complete = set(p) == set(CLUBS)
                            if complete or not cache.get("players"):
                                cache["players"], cache["stats_asof"] = p, now.isoformat()
                            watch = freeze_daily_watch(cache.get("watch"), p, now, CLUBS)
                            if watch is not None:
                                cache["watch"] = watch
                        continue
                    is_team = key.startswith("team:")
                    if is_team:
                        code = key.split(":",1)[1]
                        meta = payload.get("requestedSeason") or payload.get("season") or {}
                        if (_club(payload.get("team") or {}) != code or str(meta.get("year")) != str(season)
                                or _season_type(meta.get("type")) != "2" or len(payload["events"]) < 70):
                            continue
                        available.add(code)
                    for entry in payload["events"]:
                        g = _game(entry, season, assume_regular=is_team)
                        if g is None or (is_team and code not in {g["home"], g["away"]}):
                            continue
                        k = _key(g)
                        prev = games.get(k)
                        # Retain venue evidence if a later response omits it.
                        if prev and g["neutral"] is None:
                            g["neutral"] = prev.get("neutral")
                        games[k] = g
                    cache["schedule_asof"] = now.isoformat()
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    continue
    if pending or bootstrapped:
        cache.update(games=games, available=sorted(available))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")) + "\n")
    return (matchup_records(schedule, games, available, now),
            build_team_archive(season, games, available, cache.get("players", {}), cache.get("stats_asof"),
                               now, cache.get("schedule_asof"), cache.get("watch")))
