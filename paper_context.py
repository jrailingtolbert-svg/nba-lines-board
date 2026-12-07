"""Public, point-in-time basketball evidence; never a paper-selection or simulation input."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from math import isfinite
import re
from unicodedata import normalize
from urllib.parse import urlsplit

TEAM = re.compile(r"^[A-Z]{3}$")
STATUS = {"Available", "Probable", "Questionable", "Doubtful", "Out"}
TEAM_STATUS = {"submitted", "not_submitted", "not_listed", "confirmed_clear"}
BOX = {"MIN": "min", "PTS": "pts", "REB": "reb", "AST": "ast", "STL": "stl",
       "BLK": "blk", "TO": "to", "FGM": "fgm", "FGA": "fga", "3PM": "fg3m",
       "3PA": "fg3a", "FTM": "ftm", "FTA": "fta", "PF": "pf"}


def _d(v):
    try:
        if isinstance(v, date) and not isinstance(v, datetime):
            return v
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def _moment(v):
    try:
        x = datetime.fromisoformat(v)
        return x.astimezone(timezone.utc) if x.utcoffset() is not None else None
    except (TypeError, ValueError):
        return None


def _text(v, size):
    if not isinstance(v, str) or not v.strip() or len(v) > size or any(ord(c) < 32 for c in v):
        return None
    return v.strip()


def _num(x):
    return type(x) in (int, float) and isfinite(x) and x >= 0


def _team(v):
    return isinstance(v, str) and TEAM.fullmatch(v) is not None


def _day_et(v):
    from zoneinfo import ZoneInfo
    return v.astimezone(ZoneInfo("America/New_York")).date()


def _key(v):
    return re.sub(r"[^a-z0-9]", "", normalize("NFKD", v).encode("ascii", "ignore").decode().lower())


def _safe_games(rows):
    """The input rows must already be validated regular-season finals by ingestion."""
    if isinstance(rows, dict):
        rows = rows.values()
    by_event = {}
    conflicts = set()
    for g in rows or ():
        if not isinstance(g, dict):
            continue
        day, away, home, hp, ap = (g.get(k) for k in ("date", "away", "home", "hp", "ap"))
        try:
            ok = (_d(day) is not None and _team(away) and _team(home) and away != home
                  and all(_num(x) and 0 < x < 400 and x == int(x) for x in (hp, ap)) and hp != ap)
        except (ValueError, OverflowError):
            continue
        if not ok:
            continue
        day = _d(day).isoformat()
        k = (day, away, home)
        if k in by_event and (hp, ap) != (by_event[k]["hp"], by_event[k]["ap"]):
            conflicts.add(k)
            continue
        neutral = g.get("neutral")
        x = dict(date=day, away=away, home=home, hp=int(hp), ap=int(ap),
                 neutral=neutral if type(neutral) is bool else None)
        if k not in by_event or by_event[k]["neutral"] is None:
            by_event[k] = x
    return [g for k, g in sorted(by_event.items()) if k not in conflicts]


def head_to_head(rows, home, away, before_date, limit=6):
    """Current home team's margin across both venues; only dates strictly before cutoff."""
    games = [g for g in rows if g["date"] < before_date and {g["home"], g["away"]} == {home, away}][-limit:]
    margins = [(g["hp"] - g["ap"]) * (1 if g["home"] == home else -1) for g in games]
    n = len(games)
    return dict(n=n, home_w=sum(m > 0 for m in margins), away_w=sum(m < 0 for m in margins),
                home_avg_margin=round(sum(margins) / n, 1) if n else None,
                games=[{k: g[k] for k in ("date", "home", "away", "hp", "ap", "neutral")} for g in reversed(games)])


def _orient(game, code):
    home = game["home"] == code
    venue = "neutral" if game["neutral"] is True else ("home" if home else "away") if game["neutral"] is False else "unknown"
    return dict(date=game["date"], venue=venue,
                points=game["hp"] if home else game["ap"], opponent_points=game["ap"] if home else game["hp"],
                opponent=game["away"] if home else game["home"])


def _team_sample(games):
    n = len(games)
    w = sum(g["points"] > g["opponent_points"] for g in games)
    p, a = (sum(x[k] for x in games) for k in ("points", "opponent_points"))
    return dict(n=n, w=w, l=n-w, ppg=round(p/n, 1) if n else None,
                opp_ppg=round(a/n, 1) if n else None, margin=round((p-a)/n, 1) if n else None,
                dates=[x["date"] for x in reversed(games)])


def _box_sample(rows):
    used = {v: [r[k] for _, r in rows if _num(r.get(k))] for k, v in BOX.items()}
    sample=[]
    for d,r in reversed(rows):
        values={v:r[k] for k,v in BOX.items() if _num(r.get(k))}
        measures=[values.get(k) for k in ("pts","reb","ast","stl","blk")]
        if all(_num(x) for x in measures):
            tens=sum(x>=10 for x in measures)
            values.update(dd=int(tens>=2),td=int(tens>=3))
        sample.append({"date":d,**values})
    return dict(n=len(rows), dates=[d for d, _ in reversed(rows)], games=sample,
                **{v: round(sum(ns)/len(ns), 1) if ns else None for v, ns in used.items()},
                stat_n={v: len(ns) for v, ns in used.items()})


def _player_bins(raw):
    clubs = defaultdict(dict)
    for key, values in (raw or {}).items():
        if not isinstance(key, tuple) or len(key) != 2 or not _team(key[0]) or not isinstance(key[1], str):
            continue
        club, player = key[0], _key(key[1])
        if not player or len(player) > 90:
            continue
        per_date = {}
        ambiguous = set()
        for d0, row in values:
            d = _d(d0)
            if d is None or not isinstance(row, dict) or not _num(row.get("MIN")) or row["MIN"] <= 0:
                continue
            d = d.isoformat()
            facts = {k: row[k] for k in BOX if _num(row.get(k))}
            name = _text(row.get("player_name"), 90)
            if name is not None and _key(name) == player:
                facts["player_name"] = name
            if d in per_date and any(per_date[d].get(k) != facts.get(k) for k in BOX):
                ambiguous.add(d)
            elif d not in per_date or "player_name" in facts:
                per_date[d] = facts
        clubs[club][player] = sorted((d, row) for d, row in per_date.items() if d not in ambiguous)
    return clubs


def _injuries(snapshots, codes, matchup_day):
    if isinstance(snapshots, dict):
        snapshots = [snapshots]
    out = {}
    for row in snapshots or []:
        if not isinstance(row, dict) or row.get("status") != "available":
            continue
        t = _moment(row.get("published_at"))
        checked = _moment(row.get("checked_at"))
        source = _text(row.get("source"), 275)
        try:
            u = urlsplit(source or "")
        except ValueError:
            continue
        if (t is None or checked is None or t > checked or _day_et(t) > matchup_day or
                u.scheme != "https" or u.netloc != "ak-static.cms.nba.com" or
                not u.path.startswith("/referee/injury/") or not u.path.endswith(".pdf")):
            continue
        teams = {}
        for code in codes:
            entry = (row.get("teams") or {}).get(code)
            if not isinstance(entry, dict) or entry.get("status") not in TEAM_STATUS:
                continue
            players = {}
            for r in entry.get("players") or ():
                if not isinstance(r, dict):
                    continue
                name = _text(r.get("player"), 90)
                status = r.get("status")
                reason = _text(r.get("reason"), 180)
                if not name or not isinstance(status, str) or status.title() not in STATUS:
                    continue
                players[_key(name)] = {"name": name, "status": status.title(), "reason": reason}
            teams[code] = {"status": entry["status"], "players": list(players.values())}
        if teams and t not in out:
            out[t] = {"published_at": t.isoformat(), "checked_at": checked.isoformat(),
                      "source": source, "teams": teams}
    return [out[t] for t in sorted(out)]


def build_paper_context(schedule, verified_games, player_history=None, injury_games=None, *,
                        prior_h2h=(), events=None, max_prior_days=2):
    """Build strictly earlier-date evidence snapshots. Use latest cutoff no later than lock date."""
    verified = _safe_games(verified_games)
    pair_groups = defaultdict(list)
    hist = _safe_games([*_safe_games(prior_h2h), *verified])
    for g in hist:
        pair_groups[frozenset((g["away"], g["home"]))].append(g)
    team_games = defaultdict(list)
    opponent_on = defaultdict(dict)
    for g in verified:
        for code in (g["away"], g["home"]):
            x = _orient(g, code)
            team_games[code].append(x)
            day = g["date"]
            if day in opponent_on[code]:
                opponent_on[code][day] = None  # Ambiguous date cannot identify the opponent.
            else:
                opponent_on[code][day] = x["opponent"]
    role_rows = _player_bins(player_history)
    requested = set(schedule) if events is None else set(events)
    exact = {(g["date"], g["away"], g["home"]): g for g in verified}
    selected = {}
    for event in sorted(e for e in requested if isinstance(e, str)):
        g = schedule.get(event)
        if not isinstance(g, dict) or g.get("cancelled"):
            continue
        day = _d(event.split(":", 1)[0])
        away, home = g.get("away"), g.get("home")
        if day is None or not _team(away) or not _team(home) or away == home or event != f"{day}:{away}@{home}":
            continue
        date_key = day.isoformat()
        neutral = g.get("neutral_site") is True or exact.get((date_key, away, home), {}).get("neutral") is True
        form = []
        for back in range(max(0, min(7, max_prior_days)) + 1):
            cutoff = (day-timedelta(days=back)).isoformat()
            teams, players = {}, {}
            for code, opp, venue in ((away, home, "away"), (home, away, "home")):
                venue = "neutral" if neutral else venue
                earlier = [x for x in team_games[code] if x["date"] < cutoff]
                venue_sample = _team_sample([x for x in earlier if x["venue"] == venue])
                venue_sample.update(label=venue, unknown_venue=sum(x["venue"] == "unknown" for x in earlier))
                teams[code] = {"last5": _team_sample(earlier[-5:]), "venue": venue_sample}
                role = {}
                for name, appearances in role_rows[code].items():
                    pool = [x for x in appearances if x[0] < cutoff]
                    if pool:
                        # No position/defender inference. Team/date must identify a verified opponent.
                        versus = [x for x in pool if opponent_on[code].get(x[0]) == opp][-5:]
                        role[name] = {"name": next((r.get("player_name") for _, r in reversed(pool)
                                                    if r.get("player_name")), None),
                                      "recent": _box_sample(pool[-5:]), "versus": _box_sample(versus)}
                players[code] = role
            form.append({"before_date": cutoff, "teams": teams, "players": players,
                         "h2h": head_to_head(pair_groups[frozenset((away, home))], home, away, cutoff)})
        selected[event] = {"event": event, "date": date_key, "home": home, "away": away,
                           "neutral_site": neutral, "snapshots": form,
                           "injuries": _injuries((injury_games or {}).get(event), (home, away), day)}
    return selected
