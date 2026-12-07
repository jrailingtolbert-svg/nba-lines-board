"""Optional licensed event-level DraftKings feed. No API key, usage or charges by default."""
import json, os, re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from sources import day_of, num, row_id, stamp, team
BASE="https://api.the-odds-api.com/v4/sports/basketball_nba"
PROPS={
 "player_points":"Points","player_rebounds":"Rebounds","player_assists":"Assists","player_threes":"Threes",
 "player_blocks":"Blocks","player_steals":"Steals","player_blocks_steals":"Blocks + Steals","player_turnovers":"Turnovers",
 "player_points_rebounds_assists":"Pts + Reb + Ast","player_points_rebounds":"Pts + Reb","player_points_assists":"Pts + Ast",
 "player_rebounds_assists":"Reb + Ast","player_field_goals":"Field Goals Made","player_frees_made":"Free Throws Made",
 "player_frees_attempts":"Free Throws Attempted","player_double_double":"To Record a Double Double","player_triple_double":"To Record a Triple Double",
 "player_points_q1":"1Q Points","player_rebounds_q1":"1Q Rebounds","player_assists_q1":"1Q Assists"}
ALTERNATES=[x+"_alternate" for x in list(PROPS)[:12] if x!="player_blocks_steals"]
GAME_KEYS=("h2h","spreads","totals","alternate_spreads","alternate_totals")
def safe_url(route,params):
    return BASE+route+"?"+urlencode(params)
def call(route,params):
    req=Request(safe_url(route,params),headers={"User-Agent":"NBA Research Board/1.0","Accept":"application/json"})
    with urlopen(req,timeout=15) as f:return json.loads(f.read(8*1024*1024))
from pregame_guard import guarded, phase_ok
from dk_capture import timestamps, prop_tags, record_total
from prop_quote import annotate, parse_american

def parse_event(event,start,now,teams=None):
    lines=[];out={}
    cutoff=stamp(start)
    for book in event.get("bookmakers", []):
        if book["key"]!="draftkings":continue
        for m in book.get("markets",[]):
            key=m["key"];t=m.get("last_update") or book.get("last_update")
            if not phase_ok(event,book,m) or not guarded(t,now,now,cutoff,trusted_pregame=True):continue
            timing=timestamps(now, quote=m.get("last_update"), quote_kind="provider_market_last_update")
            sides=[]
            for item in m.get("outcomes",[]):
                n=item.get("name","").casefold()
                line=num(item.get("point"));price=parse_american(item.get("price"))
                if price is None or abs(price)<100:continue
                if key in GAME_KEYS:
                    ident=n if n in ("over","under") else team(item.get("name",""))
                    if ident:sides.append(dict(side=ident,line=line,american=price))
                    continue
                label=PROPS.get(key.removesuffix("_alternate"))
                player=(item.get("description") or "").strip()
                if not label or not player or n not in ("over","under","yes","no"):continue
                if line is None and key in ("player_double_double","player_triple_double"):line=.5
                if line is None:continue
                norm=lambda x:re.sub(r"[^a-z0-9]","",x.lower())
                ident=norm(player)
                tcode=(teams or {}).get(ident,"")
                p=out.setdefault((ident,label,line,key,t),dict(player=player,team=tcode,market=label,line=line,
                    prices={},quote=t,variant="alternate" if key.endswith("_alternate") else "standard",source="The Odds API",source_market_key=key,**timing))
                p["prices"]["O" if n in ("over","yes") else "U"]=int(price)
            if sides:
                lines.append(dict(book="draftkings",market=key,quote=t,sides=sides,source="THE_ODDS_API",observed_at=now.isoformat(),phase="prematch",start=cutoff.isoformat(),is_main_line=not key.startswith("alternate_"),**timing))
    prop_tags(out.values())
    return lines,[annotate(r) for r in out.values()]

def fetch_extended(schedule,now,props,history,request=call,key=None,cap=None,totals_capture=None,clock=None):
    k=key or os.getenv("NBA_ODDS_API_KEY")
    if not k:return {"status":"not_configured","games":0}
    # Never print an authenticated URL or exception containing a URL.
    try:
        budget=min(15,max(1,cap or int(os.getenv("NBA_ODDS_EVENT_CAP","4"))))
        events=request("/events",{"apiKey":k,"dateFormat":"iso"})
    except Exception as e:
        return {"status":"unavailable","games":0,"reason":type(e).__name__}
    candidates=[]
    for e in events:
        h,a=team(e["home_team"]),team(e["away_team"])
        if not h or not a:continue
        keyid=row_id(day_of(e["commence_time"]),h,a)
        g=schedule.get(keyid)
        if not g or not g.get("start") or g["state"]!="pre":continue
        t=min(stamp(e["commence_time"]),stamp(g["start"]))
        if timedelta(0)<t-now<=timedelta(hours=18):candidates.append((t,keyid,e["id"]))
    meta={"status":"ok","eligible":len(candidates),"games":0,"quota_event_cap":budget,"errors":0}
    # Spread calls across a quota-capped slate rather than always preferring the first team.
    # Prioritize games whose last provider capture is missing or oldest.
    ranked=sorted(candidates,key=lambda x:(props.get(x[1],{}).get("api_seen",""),x[0]))
    for tip,eid,mid in ranked[:budget]:
        try:
            raw=request("/events/"+mid+"/odds",{"apiKey":k,"bookmakers":"draftkings","oddsFormat":"american",
                "markets":",".join([*GAME_KEYS,*PROPS,*ALTERNATES])})
            if raw.get("id")!=mid or row_id(day_of(raw["commence_time"]),team(raw["home_team"]),team(raw["away_team"]))!=eid:continue
            p=props.get(eid,{})
            alias={re.sub(r"[^a-z0-9]","",r["player"].lower()):r["team"] for r in p.get("rows",[]) if r.get("team")}
            observed=clock() if clock else now
            tip=min(tip,stamp(raw["commence_time"]))
            lines,rows=parse_event(raw,tip.isoformat(),observed,alias)
            if totals_capture is not None:
                for line in lines:record_total(totals_capture,eid,line,observed,tip)
            if lines:
                h=history.setdefault(eid,[])
                seen={(x["book"],x["market"],x["quote"],x.get("source")) for x in h}
                h.extend(x for x in lines if (x["book"],x["market"],x["quote"],x.get("source")) not in seen)
                h.sort(key=lambda x:stamp(x["quote"]),reverse=True)
            if rows:
                unique={}
                for r in sorted(rows,key=lambda x: x["variant"] != "alternate"):
                    unique[r["player"],r["market"],r["line"]]=r
                for r in p.get("rows",[]):
                    k2=(r["player"],r["market"],r["line"])
                    if k2 not in unique and not p.get("api_seen"):unique[k2]=dict(r,source="Moonshot Parlays",quote=p["quote"])
                props[eid]=dict(source="https://the-odds-api.com/sports/nba-odds.html",quote=max(x["quote"] for x in rows),
                               tip=tip.isoformat(),rows=list(unique.values()),api_seen=observed.isoformat(),seen=observed.isoformat())
            meta["games"]+=int(bool(lines or rows))
        except Exception:meta["errors"]+=1
    return meta
