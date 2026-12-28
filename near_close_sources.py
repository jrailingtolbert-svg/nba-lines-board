"""Normalize narrowly timed, pregame public quote observations; none are official closing prices."""
from datetime import timedelta, timezone
from math import isfinite
import re

from pregame_guard import BUFFER, dt, phase_ok
from prop_quote import parse_american, prop_quote
from sources import ET, row_id, team

T3 = timedelta(minutes=3)
POLL_WINDOW = timedelta(minutes=15)
T60 = timedelta(minutes=60)
MAX_QUOTE_AGE = timedelta(minutes=15)
BOOKS = {"draftkings": "draftkings", "circasports": "circasports",
         "lowvig": "lowvig", "lowvigag": "lowvig"}
MARKETS = ("h2h", "spreads", "totals")
RELAY_URL = "https://github.com/kevbowl/odds-fetcher/blob/main/odds/nba.json"
PROP_URL = re.compile(r"https://moonshotparlays\.com/props/nba/[a-z0-9-]+/")


def _aware(value):
    try:
        return dt(value)
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def _as_utc(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def _num(value):
    return value if type(value) in (int, float) and isfinite(value) else None


def _official_start(event, game):
    if (not isinstance(game, dict) or game.get("state") != "pre" or game.get("cancelled")
            or game.get("final") or not phase_ok(game)):
        return None
    start = _aware(game.get("start"))
    home, away = game.get("home"), game.get("away")
    if start and isinstance(home, str) and isinstance(away, str) and home != away:
        if row_id(start.astimezone(ET).date().isoformat(), home, away) == event:
            return start
    return None


def _relay_key(row):
    if not isinstance(row, dict) or row.get("sport_key") != "basketball_nba" or not phase_ok(row):
        return None
    start = _aware(row.get("commence_time"))
    h, a = (row.get(field) for field in ("home_team", "away_team"))
    if start is None or not isinstance(h, str) or not isinstance(a, str):
        return None
    h, a = team(h), team(a)
    if h and a and h != a:
        return row_id(start.astimezone(ET).date().isoformat(), h, a)
    return None


def match_relay(schedule, relay):
    """Match exactly one safe NBA relay row per official pregame event."""
    out, duplicate = {}, set()
    for row in relay if isinstance(relay, list) else []:
        event = _relay_key(row)
        if event is None or _official_start(event, schedule.get(event)) is None:
            continue
        if event in out:
            duplicate.add(event)
        out[event] = row
    return {event: row for event, row in out.items() if event not in duplicate}


def _prop_tip(event, prop):
    if (not isinstance(prop, dict) or prop.get("event") != event or not phase_ok(prop)
            or not PROP_URL.fullmatch(str(prop.get("source", "")))):
        return None
    tip = _aware(prop.get("tip"))
    return tip if tip and tip.astimezone(ET).date().isoformat() == event.split(":", 1)[0] else None


def trusted_tip(event, game, relay_event=None, prop=None):
    """Earliest known listed tip, never a claim about actual on-court tip."""
    official = _official_start(event, game)
    if official is None:
        return None
    book = _aware(relay_event.get("commence_time")) if _relay_key(relay_event) == event else None
    return min(t for t in (official, book, _prop_tip(event, prop)) if t is not None)


def _in_window(seen, tip, window_start=T3, window_end=BUFFER):
    return seen is not None and tip - window_start <= seen < tip - window_end


def _sides(game, kind, market):
    outcomes = market.get("outcomes")
    if not isinstance(outcomes, list) or len(outcomes) != 2:
        return None
    sides = []
    for item in outcomes:
        if not isinstance(item, dict):
            return None
        name = item.get("name")
        if not isinstance(name, str):
            return None
        side = name.lower() if kind == "totals" else team(name)
        line = _num(item.get("point"))
        price = parse_american(item.get("price"))
        if price is None or not phase_ok(item):
            return None
        if kind == "h2h" and item.get("point") is not None:
            return None
        if kind != "h2h" and line is None:
            return None
        sides.append(dict(side=side, line=line, american=price))
    expected = {"over", "under"} if kind == "totals" else {game["home"], game["away"]}
    if {r["side"] for r in sides} != expected:
        return None
    a, b = (r["line"] for r in sides)
    if kind == "spreads" and (a != -b or abs(a) >= 100):
        return None
    if kind == "totals" and (a != b or not 0 < a < 500):
        return None
    return sorted(sides, key=lambda row: row["side"])


def _game_markets(event, game, relay, seen):
    if _relay_key(relay) != event or not isinstance(relay.get("bookmakers"), list):
        return {}
    by_book = {}
    for bk in relay["bookmakers"]:
        if not isinstance(bk, dict) or not phase_ok(bk):
            continue
        book = BOOKS.get(str(bk.get("key")))
        if book:
            by_book.setdefault(book, []).append(bk)
    filtered = {}
    for book, records in by_book.items():
        if len(records) != 1:
            continue
        bk = records[0]
        if not isinstance(bk.get("markets"), list):
            continue
        for kind in MARKETS:
            matches = [m for m in bk["markets"] if isinstance(m, dict) and m.get("key") == kind]
            if len(matches) != 1 or not phase_ok(matches[0]):
                continue
            market = matches[0]
            stamp = _aware(market.get("last_update"))
            if not stamp or not timedelta(0) <= seen-stamp <= MAX_QUOTE_AGE:
                continue
            sides = _sides(game, kind, market)
            if not sides:
                continue
            filtered.setdefault(book, []).append({
                "book": book, "market": kind, "sides": sides, "phase": "prematch",
                "is_main_line": True, "quote_time_utc": _as_utc(stamp),
                "quote_time_kind": "provider_market_last_update", "observed_at_utc": _as_utc(seen),
                "quote_age_seconds": round((seen-stamp).total_seconds(), 3),
            })
    return filtered


def _props(event, game, prop, seen):
    tip = _prop_tip(event, prop)
    if tip is None or not isinstance(prop.get("rows"), list):
        return None
    published = _aware(prop.get("quote"))
    if published is None or not tip-timedelta(days=3) <= published <= seen:
        return None
    offers = {}
    for r in prop["rows"]:
        if not isinstance(r, dict) or not phase_ok(r):
            continue
        player, market, club = r.get("player"), r.get("market"), r.get("team")
        line = _num(r.get("line"))
        if (not isinstance(player, str) or not 0 < len(player.strip()) <= 90
                or not isinstance(market, str) or not 0 < len(market.strip()) <= 60
                or any(ord(c) < 32 or ord(c) == 127 for c in player+market)
                or club not in (game["home"], game["away"])
                or line is None or not 0 <= line <= 500):
            continue
        quote = prop_quote(r.get("prices"))
        if not quote["prices"]:
            continue
        key = (club, player.strip().casefold(), market.strip().casefold(), line)
        existing = offers.get(key)
        row = dict(player=player.strip(), team=club, market=market.strip(), line=line, **quote)
        if key in offers and (existing is None or existing["prices"] != row["prices"]):
            offers[key] = None  # Conflicting or separately listed offers are never combined.
        else:
            offers[key] = row
    rows = [x for x in offers.values() if x is not None]
    if not rows:
        return None
    age = seen-published
    return {
        "book": "draftkings", "phase": "prematch", "source": prop["source"],
        "source_snapshot_at_utc": _as_utc(published), "observed_at_utc": _as_utc(seen),
        "quote_time_utc": None, "quote_time_kind": None, "is_main_line": None,
        "capture_only": True, "source_snapshot_age_seconds": round(age.total_seconds(), 3),
        "source_snapshot_older_than_15m": age > MAX_QUOTE_AGE, "rows": rows,
    }


def capture_event(event, game, relay_event, game_seen, *, prop=None, prop_seen=None, scheduled_tip=None, window_start=T3, window_end=BUFFER):
    """Archive an observed pregame snapshot, never an official sportsbook close."""
    if (window_start, window_end) not in ((T3, BUFFER), (POLL_WINDOW, BUFFER),
            (POLL_WINDOW, timedelta(minutes=10)), (T60, timedelta(minutes=55))):
        raise ValueError("Unsupported archive observation window")
    tip = trusted_tip(event, game, relay_event, prop)
    if tip is None:
        return None
    original = _aware(scheduled_tip)
    if original is not None and original.astimezone(ET).date() == tip.astimezone(ET).date():
        tip = min(tip, original)
    game_at, prop_at = _aware(game_seen), _aware(prop_seen)
    game_ok, prop_ok = _in_window(game_at, tip, window_start, window_end), _in_window(prop_at, tip, window_start, window_end)
    if not game_ok and not prop_ok:
        return None
    markets = _game_markets(event, game, relay_event, game_at) if game_ok else {}
    props = _props(event, game, prop, prop_at) if prop_ok else None
    return {
        "event": event, "home": game["home"], "away": game["away"],
        "listed_tip_utc": _as_utc(tip), "official_schedule_tip_utc": _as_utc(_official_start(event, game)),
        "relay_tip_utc": _as_utc(_aware(relay_event.get("commence_time"))) if _relay_key(relay_event)==event else None,
        "prop_tip_utc": _as_utc(_prop_tip(event, prop)),
        "window_opens_utc": _as_utc(tip-window_start), "cutoff_utc": _as_utc(tip-BUFFER),
        "benchmark": "local_relay_snapshot_not_official_close", "official_close": False,
        "game_source": RELAY_URL, "game_observed_at_utc": _as_utc(game_at) if game_ok else None,
        "game_markets": markets, "draftkings_props": props,
        "status": "captured" if markets or props else "no_eligible_quotes",
    }
