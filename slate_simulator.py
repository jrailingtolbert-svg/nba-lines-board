"""Market-anchored NBA scenario simulation, independent code but not an independent market edge.

Ancillary history schema: team -> normalized player name -> ordered oldest-first rows
with uppercase numeric PTS, REB, AST, 3PM, STL, BLK, TO, DD, TD as available. History must
be prior to the target game. A history row may carry an ISO YYYY-MM-DD "date" key.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
import random
import re
from statistics import NormalDist
import unicodedata
from original_only import SIMULATION, SIM_NOTES

VERSION = SIMULATION
ND = NormalDist()
BOOK_PRIORITY = ("draftkings", "fanduel", "betmgm", "caesars")
MARKETS = {
    "points": ("PTS",), "rebounds": ("REB",), "assists": ("AST",),
    "threes": ("3PM",), "3pointersmade": ("3PM",), "threepointersmade": ("3PM",),
    "3pointfieldgoals": ("3PM",), "3pointersattempted": ("3PA",),
    "fieldgoalsmade": ("FGM",), "freethrowsmade": ("FTM",), "freethrowsattempted": ("FTA",),
    "steals": ("STL",), "blocks": ("BLK",), "turnovers": ("TO",),
    "ptsreb": ("PTS", "REB"), "pointsrebounds": ("PTS", "REB"),
    "reboundspts": ("PTS", "REB"), "reboundspoints": ("PTS", "REB"), "rebpts": ("PTS", "REB"),
    "ptsast": ("PTS", "AST"), "pointsassists": ("PTS", "AST"),
    "rebast": ("REB", "AST"), "reboundsassists": ("REB", "AST"), "assistsrebounds": ("REB", "AST"),
    "ptsrebast": ("PTS", "REB", "AST"), "ptsrebsasts": ("PTS", "REB", "AST"),
    "pointsreboundsassists": ("PTS", "REB", "AST"), "pra": ("PTS", "REB", "AST"),
    "stealsblocks": ("STL", "BLK"), "blockssteals": ("STL", "BLK"),
    "torecordadoubledouble": ("DD",), "doubledouble": ("DD",),
    "torecordatripledouble": ("TD",), "tripledouble": ("TD",),
}

def _norm(name):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(name)).lower())

def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None

def _prob(odds):
    n = _num(odds)
    if n is None or abs(n) < 100:
        return None
    return 100 / (n + 100) if n > 0 else -n / (-n + 100)

def _fair(p, other):
    a, b = _prob(p), _prob(other)
    return a / (a + b) if a is not None and b is not None else None

def _rng(*parts):
    return random.Random(int.from_bytes(hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).digest()[:8], "big"))

def _split(hist, condition):
    n = sum(hist.values())
    won = lost = push = 0
    for value, count in hist.items():
        s = condition(value)
        if abs(s) < 1e-9:
            push += count
        elif s > 0:
            won += count
        else:
            lost += count
    return tuple(round(x / n, 6) for x in (won, lost, push))

def _booksort(book):
    return (BOOK_PRIORITY.index(book) if book in BOOK_PRIORITY else len(BOOK_PRIORITY), book)

def _market_anchors(lines, home, away):
    found = {}
    for row in sorted(lines, key=lambda r: _booksort(r.get("book", ""))):
        kind = row.get("market")
        if kind not in ("h2h", "spreads", "totals") or kind in found:
            continue
        pairs = {r.get("side"): r for r in row.get("sides", ())}
        ks = ("over", "under") if kind == "totals" else (home, away)
        if len(row.get("sides", ())) != 2 or not all(k in pairs for k in ks):
            continue
        x, y = (pairs[k] for k in ks)
        fair = _fair(x.get("american"), y.get("american"))
        l1, l2 = _num(x.get("line")), _num(y.get("line"))
        if fair is None:
            continue
        if kind == "spreads" and (l1 is None or l2 is None or abs(l1 + l2) > 1e-9):
            continue
        if kind == "totals" and (l1 is None or l2 is None or l1 != l2 or not 120 < l1 < 340):
            continue
        found[kind] = dict(book=row.get("book"), quote=row.get("quote"), line=l1, fair=fair)
    return found

def _score_distributions(game, lines, draws):
    a = _market_anchors(lines, game.get("home"), game.get("away"))
    s, m, t = a.get("spreads"), a.get("h2h"), a.get("totals")
    margin_sd, total_sd = 13.0, 19.0
    if s and m:
        den = ND.inv_cdf(m["fair"]) - ND.inv_cdf(s["fair"])
        if abs(den) > 0.05:
            candidate = -s["line"] / den
            if 8 <= candidate <= 22:
                margin_sd = candidate
    margin = -s["line"] + margin_sd * ND.inv_cdf(s["fair"]) if s else (
        margin_sd * ND.inv_cdf(m["fair"]) if m else None)
    total = t["line"] + total_sd * ND.inv_cdf(t["fair"]) if t else None
    if margin is None and total is None:
        return None, {}, {}
    rng = _rng(game.get("id"), a, VERSION, "score")
    margins, totals = Counter(), Counter()
    for _ in range(draws):
        mg = rng.gauss(margin or 0.0, margin_sd)
        tg = rng.gauss(total or 225.0, total_sd)
        home, away = max(0, round((tg + mg) / 2)), max(0, round((tg - mg) / 2))
        if home == away:
            if rng.random() < 0.5:
                home += 1
            else:
                away += 1
        margins[home - away] += 1
        totals[home + away] += 1
    result = dict(home=round((total + margin) / 2, 2) if total is not None and margin is not None else None,
                  away=round((total - margin) / 2, 2) if total is not None and margin is not None else None,
                  margin_sd=round(margin_sd, 2), total_sd=total_sd, total_mean=round(total, 2) if total is not None else None,
                  margin_mean=round(margin, 2) if margin is not None else None,
                  anchor_book=(s or m or t)["book"], anchors=a, basis="market_anchored_no_vig")
    return result, margins if margin is not None else {}, totals if total is not None else {}

def _status_lookup(injuries):
    source = (injuries or {}).get("teams", injuries or {})
    out = {}
    for team, value in source.items():
        if not isinstance(value, (dict, list)):
            continue
        rows = value.get("players", ()) if isinstance(value, dict) else value
        for r in rows:
            p = r.get("player") or r.get("name")
            if p:
                out[(team, _norm(p))] = r.get("status")
    return out

def _prop_sides(g):
    main = g.get("props") or {}
    quotes = []
    if isinstance(main, dict) and isinstance(main.get("rows"), list):
        quotes.extend({**r, "book": r.get("book") or "draftkings", "quote": r.get("quote", main.get("quote"))}
                      for r in main["rows"])
    elif isinstance(main, list):
        quotes.extend({**r, "book": r.get("book") or "draftkings"} for r in main)
    quotes.extend(g.get("alternate_book_props") or ())
    quotes.extend({**r, "book": "underdog"} for r in (g.get("other_props") or ()))
    return quotes

def _historical(history, team, player, market, date):
    if not isinstance(history, dict):
        return []
    data = history.get((team, player))
    if data is None:
        sub = history.get(team)
        data = sub.get(player) if isinstance(sub, dict) else None
    if not data:
        return []
    vals = []
    for row in data:
        if not isinstance(row, dict) or (row.get("date") and date and str(row["date"])[:10] >= date):
            continue
        n = [_num(row.get(key)) for key in market]
        if market in (("DD",), ("TD",)) and n[0] is None:
            cats = [_num(row.get(x)) for x in ("PTS", "REB", "AST", "STL", "BLK")]
            if None not in cats:
                n = [float(sum(v >= 10 for v in cats) >= (2 if market == ("DD",) else 3))]
        if None not in n and all(v >= 0 for v in n):
            vals.append(sum(n))
    return vals[-25:]

def _poisson_weights(lam):
    p = math.exp(-lam)
    probs = [p]
    for k in range(1, max(34, math.ceil(lam + 12 * math.sqrt(lam + 1)))):
        p *= lam / k
        probs.append(p)
    return probs

def _poisson_anchor(line, fair):
    lo, hi = 0.00001, min(330.0, max(20.0, line + 15 * math.sqrt(line + 1)))
    for _ in range(38):
        mid = (lo + hi) / 2
        weights = _poisson_weights(mid)
        pl = sum(v for i, v in enumerate(weights) if i < line)
        pw = sum(v for i, v in enumerate(weights) if i > line)
        if (pw / (pw + pl) if pw + pl else 0) < fair:
            lo = mid
        else:
            hi = mid
    return _poisson_weights((lo + hi) / 2)

def _prop_groups(props):
    out = {}
    for r in props:
        kind = MARKETS.get(_norm(r.get("market", "")))
        line = _num(r.get("line"))
        price = r.get("prices") or {}
        p = _fair(price.get("O"), price.get("U")) if r.get("book") == "draftkings" else None
        if kind and line is not None and 0 < line <= 200 and p is not None:
            # For multi-line markets prefer the balanced/near-even anchor; one shared distribution.
            k = (r.get("team"), _norm(r.get("player")), kind)
            current = out.get(k)
            candidate = (abs(p - 0.5), line, p, r.get("quote"))
            if current is None or candidate[:3] < current[:3]:
                out[k] = candidate
    return out

BOX_STATS = ("MIN","PTS","REB","AST","STL","BLK","TO","FGM","FGA","3PM","3PA","FTM","FTA","PF")
OUT = frozenset(("out","inactive","did not play","dnp"))


def _distribution(cache, event, key, anchor, history, date, draws):
    """Use exactly the original prop sampler for both views."""
    ck = key, "source_market" if anchor else "history_only"
    if ck in cache:
        return cache[ck]
    team, player, kind = key
    vals = _historical(history, team, player, kind, date)
    rng = _rng(event, key, vals, anchor, VERSION)
    hist = Counter()
    pk = None
    if len(vals) >= 8:
        weights = [0.96 ** (len(vals) - i - 1) for i in range(len(vals))]
        hist = Counter(rng.choices(vals, weights=weights, k=draws))
        pk = "recent_game_history"
    elif anchor:
        _, at_line, fair, _ = anchor
        if kind in (("DD",), ("TD",)) and at_line == 0.5:
            hist = Counter(rng.choices((0, 1), weights=(1 - fair, fair), k=draws))
        elif kind not in (("DD",), ("TD",)):
            weights = _poisson_anchor(at_line, fair)
            hist = Counter(rng.choices(range(len(weights)), weights=weights, k=draws))
        if hist:
            pk = "market_only_reference"
    cache[ck] = hist, pk, len(vals)
    return cache[ck]


def _projected_box(game, quotes, history, status, anchors, cache, date, draws):
    """Display original-simulator per-stat means; no roster optimism or team summation."""
    history = history or {}
    box = {}
    for team in (game.get("away"),game.get("home")):
        if not team:
            continue
        logs = history.get(team) or {}
        dates = sorted({r["date"] for rr in logs.values() for r in rr if r.get("date") and r["date"]<date})
        recent = set(dates[-5:])
        candidates = {}
        for nk,rr in logs.items():
            # Only recent contributors, not stale former roster members from old boxes.
            rows = [r for r in rr if r.get("date") in recent and r.get("player_name")]
            if rows:
                candidates[nk] = rows[-1]["player_name"]
        for q in quotes:
            if q.get("team")==team and q.get("player"):
                candidates[_norm(q["player"])]=q["player"]
        out = []
        for nk,name in sorted(candidates.items()):
            injury=status.get((team,nk))
            blocked=str(injury).lower() in OUT
            stats={}; sources={}
            if not blocked:
                for metric in BOX_STATS:
                    k=team,nk,(metric,)
                    hist,basis,_=_distribution(cache,game.get("id"),k,anchors.get(k),history,date,draws)
                    if hist:
                        stats[metric]=round(sum(x*n for x,n in hist.items())/draws,3)
                        sources[metric]=basis
            out.append(dict(player=name,stats=stats,basis=sources,injury_status=injury,
                            out=blocked,conditional_on_play=True))
        out.sort(key=lambda r:(r["out"],-r["stats"].get("PTS",-1),-r["stats"].get("MIN",-1),r["player"].casefold()))
        box[team]=out
    return box


def simulate_game(game, injuries=None, player_history=None, draws=8000):
    """Return exact-line score and prop simulations, keeping market-only and history labels separate."""
    if not isinstance(draws, int) or not (256 <= draws <= 50000):
        raise ValueError("draws must be an integer from 256 through 50000")
    home, away = game.get("home"), game.get("away")
    lines = game.get("lines") or ()
    model, margins, totals = _score_distributions(game, lines, draws)
    outcomes = []
    for row in lines:
        market = row.get("market")
        basis = {"alternate_spreads": "spreads", "alternate_totals": "totals"}.get(market, market)
        for side in row.get("sides", ()):
            code, point = side.get("side"), _num(side.get("line"))
            hist = totals if basis == "totals" else margins
            valid = bool(hist and
                         (basis == "totals" and code in ("over", "under") and point is not None or
                          basis == "spreads" and code in (home, away) and point is not None or
                          basis == "h2h" and code in (home, away)))
            if not valid:
                pw, pl, pp = None, None, None
            elif basis == "totals":
                pw, pl, pp = _split(hist, lambda v: (v - point) * (1 if code == "over" else -1))
            else:
                pw, pl, pp = _split(hist, lambda v: v * (1 if code == home else -1) + (point or 0))
            outcomes.append(dict(book=row.get("book"), market=market, side=code, line=point,
                                 american=side.get("american"), quote=row.get("quote"), p_win=pw, p_loss=pl, p_push=pp,
                                 status="market_anchored" if valid else "unpriced"))
    report = game.get("injuries") if injuries is None else injuries
    status = _status_lookup(report)
    prop_quotes, date = _prop_sides(game), (game.get("date") or str(game.get("id", ""))[:10])
    anchors = _prop_groups(prop_quotes)
    cache = {}
    props = []
    for r in prop_quotes:
        team, name = r.get("team"), r.get("player")
        nk, kind, line = _norm(name), MARKETS.get(_norm(r.get("market", ""))), _num(r.get("line"))
        injury = status.get((team, nk))
        result = dict(book=r["book"], quote=r.get("quote"), player=name, team=team, market=r.get("market"), line=line,
                      prices=r.get("prices"), source=r.get("source"), seen=r.get("seen"), injury_status=injury, status="unpriced_unsupported",
                      p_over=None, p_under=None, p_push=None, projected=None, conditional_on_play=True)
        if str(injury).lower() in OUT:
            result["status"] = "out_no_projection"
        elif kind and line is not None and 0 <= line <= 200:
            k = team, nk, kind
            anchor = anchors.get(k) if r["book"] == "draftkings" else None
            hist, pk, n = _distribution(cache, game.get("id"), k, anchor, player_history, date, draws)
            result["history_n"] = n
            result["status"] = pk or "unpriced_no_history_or_two_sided_quote"
            if hist:
                po, pu, pp = _split(hist, lambda v: v - line)
                result.update(p_over=po, p_under=pu, p_push=pp,
                              projected=round(sum(v * n for v, n in hist.items()) / draws, 3))
                if pk == "market_only_reference":
                    result["anchor_line"], result["anchor_quote"] = anchor[1], anchor[3]
        props.append(result)
    return dict(version=VERSION, draws=draws, score=model, game_lines=outcomes, player_props=props,
                box_score=_projected_box(game, prop_quotes, player_history, status, anchors, cache, date, draws),
                injuries=dict(status=report.get("status"), published_at=report.get("published_at"), source=report.get("source"))
                          if isinstance(report, dict) else None,
                notes=SIM_NOTES)
