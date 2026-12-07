"""Independent, experimental DraftKings player-prop paper picker.

Uses observed prop thresholds and prices, not generated alternates. Probabilities
are from recency-weighted pregame player boxes, not a sportsbook/AI blend.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from math import isfinite
import json
import re
from urllib.parse import urlsplit

from player_history import norm
from pregame_guard import dt, guarded, phase_ok
from prop_quote import prop_quote
from sources import ET
from challenger_prop_settlement import confirmed_dnp

VERSION = "Challenger Props v0.1"
NEW_PAPER_ENTRIES_ENABLED = False  # Research only; existing paper entries can still settle.
EVENT = re.compile(r"(\d{4}-\d{2}-\d{2}):([A-Z]{3})@([A-Z]{3})")
LABELS = {
    "Points": ("PTS",), "Rebounds": ("REB",), "Assists": ("AST",), "3-Pointers Made": ("3PM",),
    "Steals": ("STL",), "Blocks": ("BLK",), "Turnovers": ("TO",),
    "Points + Rebounds": ("PTS","REB"), "Points + Assists": ("PTS","AST"),
    "Rebounds + Assists": ("REB","AST"), "Pts + Rebs + Asts": ("PTS","REB","AST"),
    "Blocks + Steals": ("BLK","STL"), "To Record a Double Double": ("DD",),
    "To Record a Triple Double": ("TD",),
}
CANON = {norm(k):k for k in LABELS}
CANON.update({norm(k):v for k,v in {
    "Points + Rebounds + Assists":"Pts + Rebs + Asts","Steals + Blocks":"Blocks + Steals",
    "Double Double":"To Record a Double Double","Triple Double":"To Record a Triple Double",
    "Threes":"3-Pointers Made","3PM":"3-Pointers Made","PRA":"Pts + Rebs + Asts",
    "Pts + Reb":"Points + Rebounds","Pts + Ast":"Points + Assists",
    "Reb + Ast":"Rebounds + Assists","Pts + Reb + Ast":"Pts + Rebs + Asts",
}.items()})


def number(v):
    return type(v) in (int,float) and isfinite(v)


def value(box, market):
    fields=LABELS.get(market,())
    if not fields or not all(number(box.get(k)) and box[k]>=0 and int(box[k])==box[k] for k in fields):
        return None
    vals=[int(box[k]) for k in fields]
    if fields in (("DD",),("TD",)) and vals[0] not in (0,1):
        return None
    return sum(vals)


def distribution(rows, market, line, before):
    by_day=defaultdict(list)
    for d, box in rows:
        if type(d) is date and d<before:
            by_day[d].append(box)
    stat=[]
    for d, boxes in sorted(by_day.items()):
        # Unknown or duplicate game identity never becomes a zero.
        if len(boxes)!=1:
            continue
        b=boxes[0]
        v=value(b,market)
        if v is not None and number(b.get("MIN")) and b["MIN"]>0:
            stat.append((d,v,b["MIN"],.5**((before-d).days/21)))
    if len(stat)<3:
        return None
    w=sum(weight for _,v,_,weight in stat if v>line)
    l=sum(weight for _,v,_,weight in stat if v<line)
    push=sum(weight for _,v,_,weight in stat if v==line)
    # Symmetric one-win/one-loss prior; exact pushes are possible only at integer lines.
    smoothed=w+l+2+push
    total=sum(v[3] for v in stat)
    return dict(p_over=(w+1)/(w+l+2),p_under=(l+1)/(w+l+2),p_push=push/smoothed,
                games=len(stat),history_through=stat[-1][0].isoformat(),
                observed_low=min(v[1] for v in stat),observed_high=max(v[1] for v in stat),
                mean=round(sum(v*wt for _,v,_,wt in stat)/total,2),
                minutes=round(sum(m*wt for _,_,m,wt in stat)/total,2))


def _source(s):
    try:
        u=urlsplit(s)
        return u.scheme=="https" and u.netloc=="moonshotparlays.com" and u.path.startswith("/props/nba/")
    except (ValueError, TypeError, AttributeError):
        return False


def _injury(g, club, player, now):
    report=g.get("injuries") or {}
    try:
        if (not str(report.get("source","")).startswith("https://ak-static.cms.nba.com/referee/injury/") or
                dt(report["published_at"])>now or now-dt(report["published_at"])>timedelta(hours=8)):
            return None,False
        view=(report.get("teams") or {}).get(club,{})
        if view.get("status") not in ("submitted","confirmed_clear"):
            return None,False
        peers=[r.get("status") for r in view.get("players",[]) if norm(str(r.get("player","")))==player]
        return (peers[0] if len(peers)==1 else None),len(peers)<=1
    except (KeyError,ValueError,TypeError,AttributeError):
        return None,False


def choose(games, official, offers, seen_this_run, history, now):
    """Price only pregame offers actually reread by this build, then rank each market."""
    out, skip = {}, Counter()
    day_now=now.astimezone(ET).date()
    for event in sorted(seen_this_run):
        m=EVENT.fullmatch(event)
        g=games.get(event) or {}
        sched=official.get(event) or {}
        packet=offers.get(event) or {}
        if not (m and g.get("state")=="pre" and sched.get("state")=="pre" and not sched.get("cancelled") and
                sched.get("home")==m[3] and sched.get("away")==m[2] and sched.get("id") and _source(packet.get("source"))):
            skip["unverified_matchup_or_source"]+=1
            continue
        try:
            tips=[dt(x) for x in (sched["start"],g["start"],packet["tip"])]
            quote,seen=dt(packet["quote"]),dt(packet["seen"])
            event_day=date.fromisoformat(m[1])
            if (not all(t.astimezone(ET).date()==event_day for t in tips) or event_day<day_now or
                    max(tips)-min(tips)>timedelta(minutes=30) or min(tips)-now>timedelta(hours=30) or
                    not phase_ok(packet) or not guarded(quote,seen,now,*tips,trusted_pregame=True) or
                    now-quote>timedelta(hours=6)):
                skip["quote_or_tip_cutoff"]+=1
                continue
        except (KeyError,ValueError,TypeError,AttributeError):
            skip["quote_or_tip_cutoff"]+=1
            continue
        # Duplicate exact contracts with conflicting prices cannot be treated as one snapshot.
        observed=defaultdict(list)
        for r in packet.get("rows",[]):
            player,club,line=r.get("player"),r.get("team"),r.get("line")
            label=CANON.get(norm(str(r.get("market",""))))
            if (not isinstance(player,str) or not player.strip() or len(player)>90 or
                    any(ord(c)<32 or ord(c)==127 for c in player) or club not in (m[2],m[3]) or
                    not label or not number(line) or line<0 or line>250 or not phase_ok(r) or
                    r.get("book","draftkings")!="draftkings"):
                skip["unsupported_or_malformed_contract"]+=1
                continue
            if LABELS[label] in (("DD",),("TD",)) and line!=.5:
                skip["unsupported_binary_threshold"]+=1
                continue
            key=(event,club,norm(player),label)
            if not key[2]:
                continue
            for token,price in prop_quote(r.get("prices"))["prices"].items():
                observed[key,float(line),token].append((player.strip(),price))
        cache={}
        for (key,line,token),entries in observed.items():
            if len(set(entries))!=1:
                skip["conflicting_prices"]+=1
                continue
            player,price=entries[0]
            _,club,n,label=key
            injury,report=_injury(g,club,n,now)
            if injury=="Out":
                skip["confirmed_out"]+=1
                continue
            k=(club,n,label,line)
            if k not in cache:
                cache[k]=distribution(history.get((club,n),()),label,line,min(day_now,event_day))
            estimate=cache[k]
            if not estimate:
                skip["insufficient_exact_player_history"]+=1
                continue
            side="over" if token=="O" else "under"
            p=estimate["p_"+side]
            gain=price/100 if price>0 else 100/abs(price)
            ev=(1-estimate["p_push"])*(p*gain-(1-p))
            used=out.get(key)
            if used and (used["estimated_units"],used["p"],used["side"],-used["line"]) >= (round(ev,8),round(p,8),side,-line):
                continue
            gaps=([] if report else ["injury_report"])+(["availability_uncertain"] if injury in ("Questionable","Doubtful","Game Time Decision") else [])
            out[key]=dict(model=VERSION,event=event,book="draftkings",market="PROP:"+label,
                player=player,team=club,side=side,line=line,price=price,p=round(p,8),
                push=round(estimate["p_push"],8),estimated_units=round(ev,8),
                asof=now.isoformat(),quote=quote.isoformat(),source=packet["source"],tip=min(tips).isoformat(),
                inputs=["history","quote"],coverage_gaps=gaps,sample={k:v for k,v in estimate.items() if not k.startswith("p_")},
                real_wager=False,result="PENDING",actual=None,units=None)
    return out,dict(skip)


def settle(pick, games, history, through, now, dnp=None):
    g=games.get(pick["event"],{})
    if pick["result"] not in ("PENDING","UNMATCHED"):
        return pick
    state=g.get("state")
    if state=="cancelled" or g.get("cancelled") is True:
        return {**pick,"result":"VOID","units":0}
    if state!="post" or g.get("final") is not True:
        return pick
    day=date.fromisoformat(pick["event"][:10])
    rows=[b for d,b in history.get((pick["team"],norm(pick["player"])),()) if d==day]
    box=rows[0] if len(rows)==1 else {}
    actual=value(box,pick["market"][5:]) if number(box.get("MIN")) and box["MIN"]>0 else None
    if actual is None:
        proof=(dnp or {}).get((pick["event"],pick["team"],norm(pick["player"])))
        if proof:
            return {**pick,"result":"VOID","units":0,"actual":None,"settlement_evidence":proof}
        # Never infer a DNP or zero from a missing box; keep it out of scoring.
        if through and through>=day.isoformat() and now.astimezone(ET).date()>day+timedelta(days=2):
            return {**pick,"result":"UNMATCHED"}
        return pick
    gap=(actual-pick["line"])*(1 if pick["side"]=="over" else -1)
    result="W" if gap>0 else "L" if gap<0 else "PUSH"
    price=pick["price"]
    units=round(price/100 if price>0 else 100/abs(price),6) if result=="W" else -1 if result=="L" else 0
    return {**pick,"result":result,"actual":actual,"units":units}


def _write(f,payload):
    f.parent.mkdir(parents=True,exist_ok=True)
    f.write_text(json.dumps(payload,separators=(",",":"),ensure_ascii=False,allow_nan=False)+"\n")


def publish(state,web,*,games,official,offers,seen_this_run,history,through,now,enable_new=NEW_PAPER_ENTRIES_ENABLED,fetch_box=None,injury_reports=None):
    target=state/"challenger_props"
    try:
        ready=history and 1<=(now.astimezone(ET).date()-date.fromisoformat(through)).days<=4
    except (ValueError,TypeError):
        ready=False
    if not enable_new:
        changes,skipped={},{"paper_entries_paused":1}
    else:
        changes,skipped=choose(games,official,offers,seen_this_run,history,now) if ready else ({},{"box_history_unavailable_or_stale":1})
    days=defaultdict(list)
    for f in target.glob("????-??-??.json"):
        packet=json.loads(f.read_text())
        if packet.get("date")==f.stem and packet.get("model")==VERSION:
            days[f.stem]=packet["picks"]
    locked={(p["event"],p["team"],norm(p["player"]),p["market"][5:]) for rows in days.values() for p in rows}
    new=0
    for key,p in sorted(changes.items()):
        if key not in locked:
            days[p["event"][:10]].append(p)
            new+=1
    verified={}
    if fetch_box:
        needed=set()
        for rows in days.values():
            for p in rows:
                event=p["event"]
                game=official.get(event,{})
                if (p["result"] in ("PENDING","UNMATCHED") and game.get("final") is True and
                        re.fullmatch(r"[0-9]{1,16}",str(game.get("id",""))) and
                        (now.astimezone(ET).date()-date.fromisoformat(event[:10])).days<=7 and
                        settle(p,official,history,through,now)["result"] in ("PENDING","UNMATCHED")):
                    needed.add(event)
        def verify(event):
            game=official[event]
            try:
                doc=fetch_box(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={game['id']}")
                return confirmed_dnp(doc,game,(injury_reports or {}).get(event,()))
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                return {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            for event,proof in zip(sorted(needed),pool.map(verify,sorted(needed))):
                verified.update({(event,*key):v for key,v in proof.items()})
    for d,rows in days.items():
        rows=[settle(p,official,history,through,now,dnp=verified) for p in rows]
        doc=dict(date=d,model=VERSION,picks=rows)
        for f in (target/(d+".json"),web/"challenger-props"/(d+".json")):
            _write(f,doc)
        days[d]=rows
    all_picks=[p for rows in days.values() for p in rows]
    counts=Counter(p["result"] for p in all_picks)
    scores=defaultdict(list)
    for p in all_picks:
        if p["result"] in ("W","L"):
            scores[p["market"][5:]].append((p["p"]-(p["result"]=="W"))**2)
    health=dict(model=VERSION,paper_only=True,new_picks_enabled=bool(enable_new),last_checked_utc=now.isoformat(),reread_games=len(seen_this_run),
                eligible_player_markets=len(changes),new_picks=new,results=dict(counts),skipped=skipped,
                brier_by_market={m:dict(n=len(v),brier=round(sum(v)/len(v),6)) for m,v in scores.items()})
    _write(web/"challenger-props"/"status.json",health)
    return health,all_picks
