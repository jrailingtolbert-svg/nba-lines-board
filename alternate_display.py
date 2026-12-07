"""Sanitize the display-only public alternate forecast payload."""
from datetime import date, timedelta
from math import isfinite
import re
from zoneinfo import ZoneInfo
from pregame_guard import dt

VERSION = "v0.2-frozen-22647"
ET = ZoneInfo("America/New_York")
MARKETS = frozenset(("PTS","REB","AST","3PM","STL","BLK","TO","PRA","PR","PA","RA","STL+BLK"))
EVENT = re.compile(r"(\d{4}-\d{2}-\d{2}):([A-Z]{3})@([A-Z]{3})")


def num(x):
    return type(x) in (int,float) and isfinite(x)


def public_day(value, day, now):
    date.fromisoformat(day)
    if (value.get("date") != day or value.get("version") != VERSION
            or value.get("unverified") is not True):
        return None
    clean = dict(date=day,version=VERSION,unverified=True,games={})
    for key, game in value["games"].items():
        found = EVENT.fullmatch(key)
        if not found or found[1] != day or found[2] == found[3]:
            continue
        try:
            asof, tip = dt(game["asof"]), dt(game["tipoff_utc"])
        except (ValueError,TypeError,AttributeError,KeyError):
            continue
        if (asof > now or asof + timedelta(minutes=20) >= tip
                or tip.astimezone(ET).date().isoformat() != day):
            continue
        rows=[]; seen=set()
        for r in game["rows"]:
            player,team,market = r.get("player"), r.get("team"), r.get("market")
            side,line,p = r.get("side"),r.get("line"),r.get("p")
            if (not isinstance(player,str) or not 1 <= len(player.strip()) <= 90
                or re.search(r"[\x00-\x1f]",player) or team not in found.groups()[1:]
                or not isinstance(market,str) or market not in MARKETS or side not in ("over","under")
                or not num(line) or not .5 <= line <= 200 or line % 1 != .5
                or not num(p) or not 0 <= p <= 1):
                continue
            ident=(team,player,market)
            if ident in seen:
                continue
            seen.add(ident)
            rows.append(dict(player=player,team=team,market=market,side=side,line=line,p=p))
        if rows:
            clean["games"][key] = dict(asof=asof.isoformat(),tipoff_utc=tip.isoformat(),rows=rows)
    return clean if clean["games"] else None
