"""Public, attributable odds snapshots; never import the publisher's picks or model fields."""
import hashlib
import json
import math
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

CREDIT = "https://thedropcoverage.com/api"
DROP_URL = "https://thedropcoverage.com/data/projections.json"
ET = ZoneInfo("America/New_York")
CITIES = dict(zip("Atlanta Boston Brooklyn Charlotte Chicago Cleveland Dallas Denver Detroit Golden_State Houston Indiana LA_Clippers LA_Lakers Memphis Miami Milwaukee Minnesota New_Orleans New_York Oklahoma_City Orlando Philadelphia Phoenix Portland Sacramento San_Antonio Toronto Utah Washington".lower().split(),
                  "ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split()))
CITIES.update({"los_angeles_clippers":"LAC", "los_angeles_lakers":"LAL", "la_lac":"LAC", "la_lal":"LAL", "la_c":"LAC", "la_l":"LAL"})
MARKETS = {"PTS":"Points","REB":"Rebounds","AST":"Assists","3PM":"Threes","STL":"Steals","BLK":"Blocks",
           "PRA":"Pts + Reb + Ast","PR":"Pts + Reb","PA":"Pts + Ast","RA":"Reb + Ast",
           "TO":"Turnovers","STL+BLK":"Steals + Blocks","DD":"Double Double","TD":"Triple Double"}
US_ROOT = {"draftkings","fanduel","betmgm","caesars","fanatics","bet365","espnbet","hardrockbet","bovada","betrivers"}
ALIASES = {"3pointersmade":"threes","threepointersmade":"threes","3pointfieldgoals":"threes",
           "pointsreboundsassists":"ptsrebast","pointsrebounds":"ptsreb","reboundspoints":"ptsreb",
           "pointsassists":"ptsast","assistsrebounds":"rebast","reboundsassists":"rebast",
           "rebpts":"ptsreb","astreb":"rebast", **{k.lower():re.sub(r"[^a-z0-9]","",v.lower()) for k,v in MARKETS.items()}}

def norm(value):
    return re.sub(r"[^a-z0-9]","",unicodedata.normalize("NFKD",str(value)).encode("ascii","ignore").decode().lower())

def market_key(row):
    m=norm(row["market"])
    return (row.get("book","draftkings"),row["team"],norm(row["player"]),ALIASES.get(m,m),row["line"])

def number(x):
    return float(x) if isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) else None

def american(x):
    d=number(x)
    if d is None or not 1.001<=d<=1001:
        return None
    return round(100*(d-1) if d>=2 else -100/(d-1))

def stamp(t):
    z=datetime.fromisoformat(t.replace("Z","+00:00"))
    if z.utcoffset() is None:
        raise ValueError("naive timestamp")
    return z

def club(s):
    n=str(s).strip().lower().replace(" ","_")
    return CITIES.get(n) or next((code for city,code in sorted(CITIES.items(),key=lambda t:-len(t[0])) if n.startswith(city+"_")),None)

def fetch_json(url,limit=4_000_000):
    req=Request(url,headers={"User-Agent":"NBA-Lines-Board/1.0","Accept":"application/json"})
    with urlopen(req,timeout=12) as resp:
        if resp.geturl()!=url:
            raise ValueError("unexpected redirect")
        raw=resp.read(limit+1)
        if len(raw)>limit:raise ValueError("feed size limit")
    return json.loads(raw)

from pregame_guard import phase_ok, BUFFER
from prop_quote import annotate, quote_identity
from dk_capture import timestamps

def normalize_drop(payload,schedule,now):
    day=date.fromisoformat(payload["slate_date"])
    if day != now.astimezone(ET).date():
        return {}
    games={}
    for key,g in schedule.items():
        if not key.startswith(day.isoformat()+":") or g.get("state")!="pre" or g.get("cancelled") or not g.get("start"):
            continue
        tip=stamp(g["start"])
        if tip<=now+BUFFER:continue
        games.setdefault(frozenset((g["away"],g["home"])),[]).append(key)
    results={}
    for r in payload["rows"]:
        if not isinstance(r,dict) or not phase_ok(payload,r):continue
        t,o=club(r.get("team")),club(r.get("opp"))
        matches=games.get(frozenset((t,o)),[])
        name=r.get("player")
        market=MARKETS.get(r.get("stat"))
        if len(matches)!=1 or not t or not o or t==o or not market or not isinstance(name,str) or not 1<=len(name.strip())<=100:continue
        for q in (r,r.get("us")):
            if not isinstance(q,dict) or not phase_ok(q):continue
            book=str(q.get("book") or "").lower()
            if not re.fullmatch(r"[a-z0-9_]{2,30}",book) or book in {"underdog","prizepicks","consensus"} or (q is r and book not in US_ROOT):
                continue
            line=number(q.get("line"))
            if line is None or not 0<=line<=200:continue
            odds={side:p for side,v in (("O",q.get("price_over")),("U",q.get("price_under"))) if (p:=american(v)) is not None}
            side={"over":"O","under":"U"}.get(str(q.get("side")).lower())
            if side and side not in odds and (p:=american(q.get("price"))) is not None:odds[side]=p
            if not odds:continue
            x=dict(book=book,player=name.strip(),team=t,market=market,line=line,prices=odds,source=CREDIT,quote=None,
                   is_main_line=None,line_type_source="unverified",**timestamps(now))
            items=results.setdefault(matches[0],{})
            k=market_key(x)
            old=items.get(k)
            if old is None or len(x["prices"])>len(old["prices"]):items[k]=annotate(x)
    return {k:[v[q] for q in sorted(v)] for k,v in sorted(results.items())}

def capture_drop(schedule,now,state):
    """One request and one distinct archive entry per changed game snapshot."""
    data=fetch_json(DROP_URL)
    rows=normalize_drop(data,schedule,now)
    day=now.astimezone(ET).date().isoformat()
    if data["slate_date"] != day:
        return {"status":"wrong_slate","slate":data["slate_date"],"rows":0}
    path=Path(state)/(day+".json")
    stored=json.loads(path.read_text()) if path.exists() else {}
    changed=0
    for game,items in rows.items():
        snapshots=stored.setdefault(game,[])
        digest_rows=[{k:v for k,v in quote_identity(row).items() if k!="observed_at_utc"} for row in items]
        digest=hashlib.sha256(json.dumps(digest_rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        if snapshots and snapshots[-1]["digest"]==digest:continue
        snapshots.append(dict(source=CREDIT,seen=now.isoformat(),quote=None,rows=items,digest=digest,
                              **timestamps(now),
                              record_type="PREGAME_SOURCE_OBSERVATION"))
        changed+=1
    if changed:
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(stored,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
        tmp.replace(path)
    return {"status":"available","rows":sum(map(len,rows.values())),"dk_rows":sum(x["book"]=="draftkings" for rr in rows.values() for x in rr),
            "games":len(rows),"changed_games":changed}

def supplemental_for_game(game,store):
    path=Path(store)/(game.split(":",1)[0]+".json")
    snapshots=(json.loads(path.read_text()).get(game) or []) if path.exists() else []
    if not snapshots:return []
    last=snapshots[-1]
    return [{**r,"seen":last["seen"]} for r in last["rows"]]

def merge_props(primary,extra):
    """Exact match only. Do not override quotes with unknown sportsbook timestamps."""
    primary=primary or {}
    dk=list(primary.get("rows",[]))
    keys={market_key(r) for r in dk}
    if primary:
        dk=[{**r,"source":r.get("source") or primary["source"],"quote":r.get("quote") or primary["quote"]} for r in dk]
    others=[]
    for x in extra:
        key=market_key(x)
        if key in keys:continue
        keys.add(key)
        (dk if x["book"]=="draftkings" else others).append(x)
    return ({"quote":None,**primary,"rows":[annotate(r) for r in dk]} if dk else None),[annotate(r) for r in others]

