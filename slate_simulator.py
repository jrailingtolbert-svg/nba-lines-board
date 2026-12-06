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
from role_engine import matchup, with_draws, player_prop_draws

VERSION = "Market Scenario Simulator v1"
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

def simulate_game(game, injuries=None, player_history=None, draws=8000, role_context=None, play_context=None):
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
        if str(injury).lower() in ("out", "inactive", "did not play", "dnp"):
            result["status"] = "out_no_projection"
        elif kind and line is not None and 0 <= line <= 200:
            k = team, nk, kind
            anchor = anchors.get(k) if r["book"] == "draftkings" else None
            basis = "source_market" if anchor else "history_only"
            ck = k, basis
            if ck not in cache:
                vals = _historical(player_history, team, nk, kind, date)
                rng = _rng(game.get("id"), k, vals, anchor, VERSION)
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
            hist, pk, n = cache[ck]
            result["history_n"] = n
            result["status"] = pk or "unpriced_no_history_or_two_sided_quote"
            if hist:
                po, pu, pp = _split(hist, lambda v: v - line)
                result.update(p_over=po, p_under=pu, p_push=pp,
                              projected=round(sum(v * n for v, n in hist.items()) / draws, 3))
                if pk == "market_only_reference":
                    result["anchor_line"], result["anchor_quote"] = anchor[1], anchor[3]
        props.append(result)
    role_output = None
    if role_context:
        valid = isinstance(report,dict) and report.get("status")=="available" and report.get("freshness")=="fresh"
        role_output=with_draws(matchup(role_context,date,home,away,report.get("teams") if valid else {},
                                       play_context,neutral=game.get("neutral",False)),home,away,draws)
        for case in role_output.get("cases",[]):
            if case.get("score"):
                score=case["score"]
                rng=random.Random(95)  # Same draw stream as the displayed scenario summary.
                from role_engine import score_draws
                ss=score_draws(case["expected_points"][home],case["expected_points"][away],rng,draws)
                mg=Counter(h-a for h,a in ss);tt=Counter(h+a for h,a in ss)
                score["exact_lines"]=[]
                for row in outcomes:
                    kind={"alternate_spreads":"spreads","alternate_totals":"totals"}.get(row["market"],row["market"])
                    side, p = row["side"], row["line"]
                    if row["book"]!="draftkings":continue
                    if kind=="totals" and side in ("over","under") and p is not None:
                        probs=_split(tt,lambda v:(v-p)*(1 if side=="over" else -1))
                    elif side in (home,away) and (kind=="h2h" or kind=="spreads" and p is not None):
                        probs=_split(mg,lambda v:v*(1 if side==home else -1)+(0 if kind=="h2h" else p))
                    else:continue
                    score["exact_lines"].append({**row,"p_win":probs[0],"p_loss":probs[1],"p_push":probs[2]})
            cache2={}
            roster={(t,p["key"]):p for t,v in case["teams"].items() for p in v["players"]}
            case["role_props"]=[]
            for row in props:
                t, nm = row.get("team"),_norm(row.get("player"))
                pl=roster.get((t,nm))
                kind=MARKETS.get(_norm(row.get("market","")))
                if row["book"]!="draftkings" or pl is None or kind is None or row["line"] is None:continue
                if (t,nm) not in cache2:
                    hh=role_context.get("teams",{}).get(t,{}).get("players",{}).get(nm,[])
                    cache2[t,nm]=player_prop_draws(pl,hh,date,_rng(game.get("id"),t,nm,case["mode"]),min(draws,2000))
                vals=[sum(v[k] for k in kind) for v in cache2[t,nm] if all(k in v for k in kind)]
                if len(vals)<.9*min(draws,2000):continue
                o,u,push=_split(Counter(vals),lambda v:v-row["line"])
                case["role_props"].append({**row,"status":"experimental_minutes_roles","p_over":o,"p_under":u,
                                           "p_push":push,"projected":round(sum(vals)/len(vals),3)})
    return dict(version=VERSION, draws=draws, score=model, game_lines=outcomes, player_props=props,
                role_scenarios=role_output,
                injuries=dict(status=report.get("status"), published_at=report.get("published_at"), source=report.get("source"))
                          if isinstance(report, dict) else None,
                notes=["Game scores are anchored to observed market lines (with vig removed), not independently estimated.",
                       "Props use recent box-score samples where available; otherwise two-sided DraftKings quotes may provide a market-only reference.",
                       "Prop estimates are conditional on the player participating; reported Out players are not priced.",
                       "Minutes and Roles scenarios are experimental and separate from the market baseline."])


