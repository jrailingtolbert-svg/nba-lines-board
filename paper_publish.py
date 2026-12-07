"""Build public, display-only paper evidence snapshots; no forecast input."""
from datetime import date, datetime, timedelta
import json
from math import isfinite
import re
from pathlib import Path

from paper_context import build_paper_context, _key
from paper_style import GLOSSARY, SOURCE, complete_boxes, style_before
from sources import ET

EVENT = re.compile(r"\d{4}-\d{2}-\d{2}:[A-Z]{3}@[A-Z]{3}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
REPORT = re.compile(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_[^/?#]+\.pdf")


def _read(p, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def _write(p, packet):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(packet, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n")


def _date(s):
    try:
        return date.fromisoformat(s) if isinstance(s, str) and DATE.fullmatch(s) else None
    except ValueError:
        return None


def _instant(s):
    try:
        x = datetime.fromisoformat(s)
        return x if x.utcoffset() is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _requested(root, games, now, extra_picks=()):
    today = now.astimezone(ET).date()
    out, props = set(), {}
    def include(key,pick):
        out.add(key)
        if isinstance(pick.get("player"),str) and str(pick.get("market","")).startswith("PROP:"):
            props.setdefault(key,set()).add(_key(pick["player"]))
    for key, g in games.items():
        day = _date(key.split(":", 1)[0])
        if (g.get("model_report") or {}).get("paper") or (day and today <= day <= today+timedelta(days=2)
                    and g.get("state") in ("pre", "in")):
            out.add(key)
        for pick in (g.get("model_report") or {}).get("paper",()):
            if isinstance(pick,dict) and pick.get("real_wager") is False:
                include(key,pick)
    for path in (root / "ai-paper").glob("????-??-??.json"):
        doc = _read(path, {})
        if not isinstance(doc, dict) or doc.get("date") != path.stem:
            continue
        for pick in doc.get("picks", ()):
            if not isinstance(pick, dict) or pick.get("real_wager") is not False:
                continue
            key = pick.get("event")
            if isinstance(key, str) and EVENT.fullmatch(key) and key.startswith(path.stem + ":"):
                include(key,pick)
    for pick in extra_picks:
        if pick.get("real_wager") is False and EVENT.fullmatch(pick.get("event","")):
            include(pick["event"],pick)
    return out.intersection(games), props


def _capture_reports(state, root, schedule, injury_views, events, now):
    path = state / "paper_injury_context.json"
    cached = _read(path, {})
    seed = _read(root / "paper-injury-seed.json", {})
    out = {}
    for event in set(cached) | set(seed) | set(events):
        if not isinstance(event, str) or not EVENT.fullmatch(event):
            continue
        tip = _instant(schedule.get(event, {}).get("start"))
        records = {}
        # Existing software captures can be re-read; report publication is the factual timestamp.
        for r in [*(cached.get(event) or []), *(seed.get(event) or []), injury_views.get(event)]:
            if not isinstance(r, dict) or r.get("status") != "available" or not REPORT.fullmatch(r.get("source") or ""):
                continue
            pub, seen = _instant(r.get("published_at")), _instant(r.get("checked_at"))
            if not pub or not seen or not pub <= seen <= now or (tip is not None and pub >= tip):
                continue
            codes = event.split(":",1)[1].split("@")
            teams = {k: v for k, v in (r.get("teams") or {}).items() if k in codes and isinstance(v, dict)}
            if not teams:
                continue
            records.setdefault(pub,dict(status="available",published_at=pub.isoformat(),
                           checked_at=seen.isoformat(),source=r["source"],teams=teams))
        if records:
            times = sorted(records)
            # Keep the earliest and most recent evidence in an unusually long report series.
            if len(times) > 36:
                times = times[:12] + times[-24:]
            out[event] = [records[t] for t in times]
    if out != cached:
        _write(path, out)
    return out


def _rest(before_date, event_day, codes, verified):
    target = _date(event_day)
    cut = _date(before_date)
    if target is None or cut is None:
        return {}
    out = {}
    for code in codes:
        dates = sorted({d for v in verified.values()
            if code in (v.get("home"),v.get("away")) and (d:=_date(v.get("date"))) and d<cut})
        if dates:
            out[code]={"last_date":dates[-1].isoformat()}
            if cut==target:
                out[code].update(days_off=(target-dates[-1]).days-1,
                                 games_in_4_nights=1+sum((target-x).days<=3 for x in dates))
    return out


def _model_refs(game):
    """Separate exact-line Challenger reference, never passed to a picker."""
    tip = _instant(game.get("start"))
    if tip is None:
        return []
    def number(x, lo, hi):
        return type(x) in (int,float) and isfinite(x) and lo<=x<=hi
    rows=[]
    for m in (game.get("model_report") or {}).get("games",()):
        when=_instant(m.get("asof"))
        if (m.get("model")!="Challenger v0.1" or when is None or when>=tip or
                not all(number(m.get(t),0,250) for t in ("away","home"))):
            continue
        lines=[]
        for v in m.get("lines",()):
            k,side,line,p=(v.get(f) for f in ("market","side","line","p"))
            if not number(p,0,1):
                continue
            if k in ("h2h","spreads") and side in (game.get("away"),game.get("home")):
                valid=(line is None) if k=="h2h" else number(line,-100,100)
            else:
                valid=k=="totals" and side in ("over","under") and number(line,0,500)
            if valid:
                lines.append(dict(market=k,side=side,line=line,p=p))
        if lines:
            rows.append(dict(model=m["model"],asof=m["asof"],away=m["away"],home=m["home"],lines=lines))
    return sorted(rows,key=lambda m:_instant(m["asof"]))[-160:]


def publish_paper_context(root, state, webout, *, games, schedule, injuries, player_history, now, extra_picks=()):
    """Refresh display evidence for pending events; archive historical evidence once generated."""
    cache = _read(state / "team_stats_cache.json", {})
    verified = cache.get("games", {})
    extra = _read(root / "paper-h2h-prior.json", {})
    previous = extra.get("games", ()) if extra.get("season") == cache.get("season", 0)-1 else ()
    requested, props = _requested(root, games, now, extra_picks)
    official = _capture_reports(state,root,schedule,injuries,requested,now)
    directory = state / "paper_context"
    packets = {}
    for path in directory.glob("????-??-??.json"):
        data = _read(path,{})
        if isinstance(data,dict) and data.get("date")==path.stem and isinstance(data.get("games"),dict):
            packets[path.stem]=data
    targets = {k:{**games[k],**schedule.get(k,{})} for k in requested}
    compute = set()
    for e,g in targets.items():
        day = e.split(":",1)[0]
        old = packets.get(day,{}).get("games",{}).get(e)
        start = _instant(g.get("start"))
        if old is None or (g.get("state")=="pre" and start is not None and now<start):
            compute.add(e)
    selected = build_paper_context(targets,verified,player_history,official,prior_h2h=previous,events=compute)
    boxes = complete_boxes(player_history)
    for event,context in selected.items():
        day, home, away = (context[k] for k in ("date","home","away"))
        for snap in context["snapshots"]:
            cutoff = snap["before_date"]
            snap["style"] = style_before(cutoff,(home,away),verified,boxes)
            snap["rest"] = _rest(cutoff,day,(home,away),verified)
            # Exact historical game rows are needed for published props, not every roster member.
            prop_names = props.get(event,set())
            for club in (home,away):
                roles=snap["players"][club]
                injury_names={_key(player["name"]) for r in context["injuries"]
                              for player in r["teams"].get(club,{}).get("players",[])}
                leaders=sorted((k for k,v in roles.items() if v["recent"]["n"]>=3
                                and isinstance(v["recent"]["pts"],(int,float))),
                               key=lambda k: (-roles[k]["recent"]["pts"],k))[:3]
                keep=prop_names|injury_names|set(leaders)
                snap["players"][club] = {k:v for k,v in roles.items() if k in keep}
                for k,v in snap["players"][club].items():
                    if k not in prop_names:
                        v["recent"].pop("games",None)
                        v["versus"].pop("games",None)
        packet = packets.setdefault(day,{"date":day,"games":{},"sources":{
              "scores":"https://www.espn.com/nba/schedule","player_history":SOURCE,"glossary":GLOSSARY}})
        context["model_refs"] = _model_refs(targets[event])
        packet["games"][event] = context
    for e,g in targets.items():
        rec=packets.get(e.split(":",1)[0],{}).get("games",{}).get(e)
        if rec and not rec.get("model_refs") and (refs:=_model_refs(g)):
            rec["model_refs"]=refs
    for day,packet in packets.items():
        if packet["games"]:
            disk = directory / (day+".json")
            if packet!=_read(disk,{}):
                _write(disk,packet)
            _write(webout/"paper-context"/(day+".json"),packet)
    return {"games":sum(len(p["games"]) for p in packets.values()),"refreshed":len(selected),"dates":len(packets)}
