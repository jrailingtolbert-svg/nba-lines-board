"""Historical team shot profiles for display-only paper-pick explanations."""
from collections import defaultdict
from datetime import date
from math import isfinite

SOURCE = "https://github.com/llimllib/nba_data"
GLOSSARY = "https://www.nba.com/stats/help/glossary"
COUNTS = ("PTS", "FGM", "FGA", "3PM", "3PA", "FTA", "TO")
FIELDS = ("MIN", *COUNTS)


def _valid(v):
    return type(v) in (float, int) and isfinite(v) and v >= 0


def complete_boxes(player_history):
    """Team/date box totals; reject incomplete or incoherent rows."""
    by_day = defaultdict(list)
    for (team, _), rows in (player_history or {}).items():
        dates = set()
        for game_date, row in rows:
            day = game_date.isoformat() if type(game_date) is date else str(game_date)
            if day in dates:
                by_day[(day, team)].append(None)  # ambiguous duplicate player/game
            dates.add(day)
            by_day[(day, team)].append(row)
    out = {}
    for key, rows in by_day.items():
        if len(rows) < 5 or any(not row or not all(_valid(row.get(k)) for k in FIELDS) for row in rows):
            continue
        nums = {k: sum(r[k] for r in rows) for k in FIELDS}
        if not (235 <= nums["MIN"] <= 320 and 0 < nums["FGA"] and nums["FGM"] <= nums["FGA"]
                and nums["3PM"] <= min(nums["3PA"], nums["FGM"]) and nums["3PA"] <= nums["FGA"]):
            continue
        for k in ("OREB", "DREB"):
            if all(_valid(r.get(k)) for r in rows):
                nums[k] = sum(r[k] for r in rows)
        out[key] = nums
    return out


def _roll(rows):
    games = len(rows)
    fga = sum(x["FGA"] for x in rows)
    if games < 3 or fga <= 0:
        return None
    return {"games": games,
            "efg": round(100 * sum(x["FGM"] + .5 * x["3PM"] for x in rows) / fga, 1),
            "three_rate": round(100 * sum(x["3PA"] for x in rows) / fga, 1),
            "ft_rate": round(100 * sum(x["FTA"] for x in rows) / fga, 1),
            "tov": round(sum(x["TO"] for x in rows) / games, 1),
            "fg_misses": round(sum(x["FGA"]-x["FGM"] for x in rows) / games, 1)}


def _extra(rows, own):
    """Rebound rate and possession proxy from the same verified, paired boxes."""
    rates, paces = [], []
    for _, a, b in rows:
        if not own:
            a,b = b,a
        if all(_valid(x.get(k)) for x,k in ((a,"OREB"),(b,"DREB"))):
            rates.append((a["OREB"], b["DREB"]))
        if all(_valid(x.get("OREB")) and _valid(x.get("MIN")) and x["MIN"]>0
               and x["OREB"]<=x["FGA"]-x["FGM"]+x["FTA"] for x in (a,b)):
            m=(a["MIN"]+b["MIN"])/10
            if 47 <= m <= 64 and abs(a["MIN"]-b["MIN"])<=3:
                g=sum(x["FGA"]+.44*x["FTA"]-x["OREB"]+x["TO"] for x in (a,b))/2
                if 65 <= g*48/m <= 145:
                    paces.append(g*48/m)
    out={}
    if len(rates)>=3 and (total:=sum(a+b for a,b in rates))>0:
        out.update(oreb_rate=round(100*sum(a for a,_ in rates)/total,1),oreb_games=len(rates))
    if own and len(paces)>=3:
        out.update(pace=round(sum(paces)/len(paces),1),pace_games=len(paces))
    return out


def style_before(before_date, clubs, verified_games, boxes):
    """Only verified prior games; join both complete team boxes to their official scores."""
    if not isinstance(before_date, str):
        return {}
    ordered = sorted(verified_games.values() if isinstance(verified_games, dict) else verified_games,
                     key=lambda x: (x.get("date", ""), x.get("start", "")), reverse=True)
    out = {}
    for club in clubs:
        paired = []
        for g in ordered:
            day = g.get("date")
            if not isinstance(day, str) or day >= before_date or club not in (g.get("away"), g.get("home")):
                continue
            ht, at = boxes.get((day, g["home"])), boxes.get((day, g["away"]))
            if ht is None or at is None or ht["PTS"] != g.get("hp") or at["PTS"] != g.get("ap"):
                continue
            if day in {row[0] for row in paired}:
                continue
            paired.append((day, ht, at) if club == g["home"] else (day, at, ht))
            if len(paired) == 10:
                break
        own, allowed = _roll([b for _, b, _ in paired]), _roll([b for _, _, b in paired])
        if own is not None:
            out[club] = {"own": {**own,**_extra(paired,True)}, "allowed": {**allowed,**_extra(paired,False)}, "through": paired[0][0]}
    return out
