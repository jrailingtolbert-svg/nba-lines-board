"""Point-in-time rotation and team feature inputs for shared NBA forecasts."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import math
import re
import unicodedata
from urllib.request import Request, urlopen

ORIGIN = "https://basketball-data.billmill.org/nba/stats"
SOURCE = "https://github.com/llimllib/nba_data"
ESPN_ROSTER = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team}/roster"
ALIASES = {"BRK": "BKN", "CHO": "CHA", "PHO": "PHX", "GS": "GSW",
           "NY": "NYK", "NO": "NOP", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}
BASE = {"min": "MIN", "pts": "PTS", "fgm": "FGM", "fga": "FGA", "fg3m": "3PM",
        "fg3a": "3PA", "ftm": "FTM", "fta": "FTA", "tov": "TO", "ast": "AST",
        "reb": "REB", "oreb": "OREB", "dreb": "DREB", "stl": "STL", "blk": "BLK",
        "pf": "PF", "pfd": "PFD", "poss": "POSS", "off_rating": "OFF_RATING",
        "def_rating": "DEF_RATING", "pace": "PACE"}
LOG = ["game_id", "team_id", "opp_team_id", "game_date", "home", *BASE]
COLS = {
    "team_seasons": ["team_id", "nba_abbrev", "is_nba"],
    "player_seasons": ["player_id", "name"],
    "games": ["game_id", "game_date", "game_type", "home_team_id", "away_team_id", "neutral_site"],
    "schedule": ["game_id", "game_date", "start_time", "game_type", "home_team_id",
                 "away_team_id", "label", "sub_label", "subtype", "status"],
    "team_game_logs": LOG,
    "player_game_logs": ["player_id", *LOG, "usg_pct", "dd2", "td3"],
}
GAME_TYPES = {"regular_season", "playoffs", "play_in", "cup_final"}


def _date(x):
    if isinstance(x, datetime):
        return x.date()
    return x if isinstance(x, date) else date.fromisoformat(x)


def _time(x):
    if not x:
        return None
    try:
        dt = x if isinstance(x, datetime) else datetime.fromisoformat(x.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None


def norm(s):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s or "")).casefold()
                  .encode("ascii", "ignore").decode())


def canon(team):
    s = str(team or "").strip().upper()
    return ALIASES.get(s, s)


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def read_table(dataset, season, cols):
    from pyarrow import BufferReader
    from pyarrow.parquet import read_table as read_parquet
    url = f"{ORIGIN}/{dataset}/season={season}/data.parquet"
    with urlopen(Request(url, headers={"User-Agent": "NBA Research Board/1.0"}), timeout=18) as r:
        payload = r.read(16 * 1024 * 1024 + 1)
    if len(payload) > 16 * 1024 * 1024:
        raise ValueError("Parquet input exceeds size limit")
    return read_parquet(BufferReader(payload), columns=cols).to_pylist()


def _cup(row):
    if row.get("label") != "Emirates NBA Cup" and row.get("subtype") not in {"in-season", "in-season-knockout"}:
        return None
    label = (row.get("sub_label") or "").lower()
    if "quarterfinal" in label:
        return "quarterfinal"
    if "semifinal" in label:
        return "semifinal"
    if "championship" in label or row.get("game_type") == "cup_final":
        return "championship"
    if "group" in label or row.get("subtype") == "in-season":
        return "group"
    return "unspecified"


def _read_roster(team):
    url = ESPN_ROSTER.format(team={"UTA": "utah", "NOP": "no"}.get(team, team.lower()))
    with urlopen(Request(url, headers={"User-Agent": "NBA Research Board/1.0"}), timeout=10) as r:
        data = r.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("Roster input exceeds size limit")
    return json.loads(data)


def collect_rosters(clubs, reader=_read_roster):
    """Current snapshots only; historical calls should instead pass archived snapshots."""
    def read(team):
        try:
            return team, reader(team)
        except (OSError, ValueError, TypeError):
            return team, None
    with ThreadPoolExecutor(max_workers=8) as ex:
        return {t: r for t, r in ex.map(read, sorted({canon(t) for t in clubs})) if r}


def collect(as_of_date, reader=read_table, seasons=None):
    """Load prior completed records plus future schedule metadata, never future outcomes."""
    cutoff = _date(as_of_date)
    target_season = cutoff.year + (cutoff.month >= 7)
    selected = sorted({int(s) for s in (seasons or (target_season,))})
    data, counts, errors = {}, {}, {}
    team_games, player_games, appearances = defaultdict(list), defaultdict(list), defaultdict(list)
    players, teams, games, schedules = {}, {}, {}, {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        tasks = {(y, k): ex.submit(reader, k, y, c) for y in selected if y <= target_season for k, c in COLS.items()}
        for (y, k), f in tasks.items():
            try:
                data[y, k] = f.result()
            except (OSError, ValueError, TypeError, ImportError, KeyError) as exc:
                errors[f"{y}:{k}"] = type(exc).__name__
                data[y, k] = []
    for y in selected:
        get = lambda k: data.get((y, k), [])
        team_map = {str(r["team_id"]): canon(r["nba_abbrev"]) for r in get("team_seasons")
                    if r.get("is_nba") and r.get("team_id") and r.get("nba_abbrev")}
        players.update({str(x["player_id"]): x["name"] for x in get("player_seasons")
                        if x.get("player_id") and x.get("name")})
        teams.update({abbr: tid for tid, abbr in team_map.items()})
        for r in get("schedule"):
            d, gid = _date(r["game_date"]), str(r["game_id"])
            h, a = team_map.get(str(r["home_team_id"])), team_map.get(str(r["away_team_id"]))
            if h and a and r.get("game_type") in GAME_TYPES:
                s = _time(r.get("start_time"))
                schedules[d.isoformat(), h, a] = {"game_id": gid, "start_time": s.isoformat() if s else None,
                                                  "cup_stage": _cup(r), "type": r["game_type"], "status": r.get("status")}
        for r in get("games"):
            d, gid = _date(r["game_date"]), str(r["game_id"])
            h, a = team_map.get(str(r["home_team_id"])), team_map.get(str(r["away_team_id"]))
            if h and a and d < cutoff and r.get("game_type") in GAME_TYPES:
                sched = schedules.get((d.isoformat(), h, a), {})
                games[gid] = {"date": d.isoformat(), "home": h, "away": a, "neutral": bool(r.get("neutral_site")),
                              "type": r["game_type"], "season": y, **sched, "game_id": gid}
        for dataset, bins in (("team_game_logs", team_games), ("player_game_logs", player_games)):
            seen = set()
            for r in get(dataset):
                d, gid = _date(r["game_date"]).isoformat(), str(r["game_id"])
                t, o = team_map.get(str(r["team_id"])), team_map.get(str(r["opp_team_id"]))
                g = games.get(gid)
                if not g or d != g["date"] or {t, o} != {g["home"], g["away"]}:
                    continue
                pid = str(r["player_id"]) if "player_id" in r else None
                key = gid, t, pid
                if key in seen or (_num(r.get("min")) or 0) <= 0 or (pid and pid not in players):
                    continue
                seen.add(key)
                extra = dict(player_id=pid, name=players[pid], key=norm(players[pid])) if pid else {}
                row = {"date": d, "game_id": gid, "season": y, "team_id": str(r["team_id"]),
                       "team": t, "opponent": o, "home": t == g["home"] and not g["neutral"],
                       "neutral": g["neutral"], "cup_stage": g.get("cup_stage") or
                       ("non_cup" if "start_time" in g else None), **extra}
                stat_keys = dict(BASE, usg_pct="USG", dd2="DD", td3="TD") if pid else BASE
                row.update({name: n for k, name in stat_keys.items() if (n := _num(r.get(k))) is not None})
                bins[t].append(row)
                if pid:
                    appearances[pid].append(row)
            counts[f"{y}:{dataset}"] = len(seen)
    for bins in (team_games, player_games, appearances):
        for rows in bins.values():
            rows.sort(key=lambda r: (r["date"], r["game_id"]))
    teamed = {(r["game_id"], t): r for t, rows in team_games.items() for r in rows}
    games_by_team = defaultdict(list)
    for g in games.values():
        for t in ("home", "away"):
            games_by_team[g[t]].append(g)
    for t, seq in games_by_team.items():
        previous = None
        for g in sorted(seq, key=lambda g: (g["date"], g["game_id"])):
            r = teamed.get((g["game_id"], t))
            next_day = _date(g["date"])
            gap = (next_day - previous).days if previous is not None else None
            previous = next_day
            if not r:
                continue
            opp = teamed.get((r["game_id"], r["opponent"]), {})
            r.update(points=r.get("PTS"), opp_points=opp.get("PTS"), possessions=r.get("POSS"),
                     off_rating=r.get("OFF_RATING"), def_rating=r.get("DEF_RATING"),
                     back_to_back=(gap == 1) if gap is not None and gap < 30 else None)
    return {"games": games, "players": players, "teams": teams, "source": SOURCE, "cutoff": cutoff.isoformat(),
            "coverage": counts, "errors": errors, "schedules": schedules, "team_games": dict(team_games),
            "player_games": dict(player_games), "appearances": dict(appearances), "seasons": selected}


def _roster(snapshot, team, target_season, as_of):
    if not isinstance(snapshot, dict) or not as_of:
        return None, None
    stamp = _time(snapshot.get("timestamp"))
    if (not stamp or not 0 <= (as_of - stamp).total_seconds() <= 48 * 3600
            or canon(snapshot.get("team", {}).get("abbreviation")) != team
            or snapshot.get("season", {}).get("year") != target_season):
        return None, None
    active = {}
    for r in snapshot.get("athletes", ()):
        name = r.get("displayName") or r.get("fullName")
        if name and r.get("id") and (r.get("status", {}).get("type") != "not-on-roster"):
            n = norm(name)
            if n in active:
                return None, None
            active[n] = {"name": name, "espn_id": str(r["id"]),
                         "position": r.get("position", {}).get("abbreviation")}
    return (active, stamp) if len(active) >= 8 else (None, None)


def for_game(context, day, clubs=None, home=None, away=None, roster_snapshots=None, as_of=None):
    """Roster universe and per-player histories for target.

    Only dates earlier than day count as historical stats, even if as_of is after tip.
    Archived roster snapshots must be <= both as_of and scheduled tip. Otherwise
    use a labeled inferred roster based on latest known team and last 12 team games.
    """
    day = _date(day)
    iso = day.isoformat()
    inferred_clubs = (home, away) if not clubs else clubs
    clubs = sorted({canon(c) for c in inferred_clubs if c})
    schedule_key = (iso, canon(home), canon(away))
    if home and away:
        schedule = context["schedules"].get(schedule_key, {})
    else:
        matches = [r for (d, h, a), r in context["schedules"].items() if d == iso and {h, a} == set(clubs)]
        schedule = matches[0] if len(matches) == 1 else {}
    target_season = day.year + (day.month >= 7)
    now, tip = _time(as_of), _time(schedule.get("start_time"))
    now = min(now, tip) if now and tip else None
    # Compare ID-level histories, not identical-looking names across player IDs.
    ids_by_name = defaultdict(set)
    for pid, name in context["players"].items():
        ids_by_name[norm(name)].add(pid)
    out = {}
    for t in clubs:
        stats = [r for r in context["team_games"].get(t, ()) if r["date"] < iso]
        prior = [g for g in context["games"].values() if g["date"] < iso and t in (g["home"], g["away"])]
        last = max(prior, key=lambda g: g["date"], default=None)
        playable = [g for g in prior if g["season"] == target_season]
        relevant_dates = {g["date"] for g in sorted(playable, key=lambda g: g["date"], reverse=True)[:12]}
        logs = [r for r in context["player_games"].get(t, ()) if r["date"] < iso]
        by_pid = defaultdict(list)
        for r in logs:
            by_pid[r["player_id"]].append(r)
        active, stamp = _roster((roster_snapshots or {}).get(t), t, target_season, now)
        quality = "timestamped_espn_roster" if active else "inferred_recent_team_appearances"
        if active is None:
            active = {}
            for pid, rows in by_pid.items():
                last_any = next((r for r in reversed(context["appearances"][pid]) if r["date"] < iso), None)
                if (rows[-1]["date"] in relevant_dates and last_any and last_any["team"] == t
                        and len(ids_by_name.get(rows[-1]["key"], ())) == 1):
                    active[rows[-1]["key"]] = {"name": rows[-1]["name"], "player_id": pid}
        results, prior_results = {}, {}
        for n, row in active.items():
            possible = ids_by_name.get(n, ())
            # Exact unique normalized names bridge provider IDs; do not fuzzy join.
            pid = row.get("player_id") or (next(iter(possible)) if len(possible) == 1 else None)
            if pid:
                row["player_id"] = pid
                good = by_pid.get(pid, ())
                if good:
                    results[n] = list(good)
                seen_elsewhere = [r for r in context["appearances"].get(pid, ())
                                  if r["date"] < iso and r["team"] != t]
                if seen_elsewhere:
                    prior_results[n] = seen_elsewhere
        # Record exact and rounded calendar rest separately.
        last_played = _date(last["date"]) if last else None
        previous_start = _time(last.get("start_time")) if last else None
        rest_quality = "completed_game" if last else "unknown"
        # A future target can come second in a planned back-to-back even before
        # its first game tips. Don't mistake known schedule for completed data.
        planned = [(d, row) for (d, h, a), row in context["schedules"].items()
                   if context["cutoff"] <= d < iso and t in (h, a)
                   and row["status"] not in {"cancelled", "canceled", "postponed"}
                   and row.get("start_time")]
        if planned:
            d, row = max(planned, key=lambda pair: (pair[0], pair[1]["start_time"]))
            if last_played is None or _date(d) > last_played:
                last_played, previous_start = _date(d), _time(row["start_time"])
                rest_quality = "scheduled_previous_game"

        gap = (day - last_played).days if last_played else None
        if gap is not None and gap > 30:
            gap = None
        rest_hours = (tip - previous_start).total_seconds() / 3600 if tip and previous_start and gap is not None else None
        out[t] = {"team_id": context["teams"].get(t), "games": stats, "players": results,
                  "prior_team_players": prior_results, "roster": active, "recent_roster": sorted(active),
                  "roster_quality": quality, "roster_timestamp": stamp.isoformat() if stamp else None,
                  "players_with_stats": len(set(results) | set(prior_results)),
                  "rest_days": max(0, gap - 1) if gap is not None else None,
                  "back_to_back": gap == 1 if gap is not None else None,
                  "rest_hours": rest_hours, "rest_quality": rest_quality,
                  "last_game": last["date"] if last else None}
    return {"teams": out, "cutoff": iso, "cup_stage": schedule.get("cup_stage"),
            "schedule_verified": bool(schedule), "game_id": schedule.get("game_id"),
            "tip": schedule.get("start_time"), "source": context["source"],
            "coverage": context["coverage"], "errors": context["errors"]}


def actual_result(context, game_id):
    """Separate label join for walk-forward replay; never call this for features."""
    g = context["games"].get(game_id)
    if not g:
        return None
    h, a = (next((r for r in context["team_games"].get(t, ()) if r["game_id"] == game_id), None)
            for t in (g["home"], g["away"]))
    if h and a and "PTS" in h and "PTS" in a:
        return {"game_id": game_id, "home_pts": h["PTS"], "away_pts": a["PTS"],
                "home": g["home"], "away": g["away"], "date": g["date"]}
    return None
