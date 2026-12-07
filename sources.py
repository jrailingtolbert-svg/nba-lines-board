import math
from datetime import datetime
from zoneinfo import ZoneInfo
ESPN="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
ET=ZoneInfo("America/New_York")
TEAMS = dict(zip("Atlanta Boston Brooklyn Charlotte Chicago Cleveland Dallas Denver Detroit Golden_State Houston Indiana LA_LAC LA_LAL Memphis Miami Milwaukee Minnesota New_Orleans New_York Oklahoma_City Orlando Philadelphia Phoenix Portland Sacramento San_Antonio Toronto Utah Washington".split(),
 "ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split()))
def team(name):
    return {"Los Angeles Clippers":"LAC","LA Clippers":"LAC","Los Angeles Lakers":"LAL"}.get(name) or next((c for n,c in TEAMS.items() if name.startswith(n.replace("_"," ")+" ")), None)
def stamp(s): return datetime.fromisoformat(s.replace("Z","+00:00"))
ALIAS={"BRK":"BKN","CHO":"CHA","PHO":"PHX","NO":"NOP","GS":"GSW","SA":"SAS","NY":"NYK","WSH":"WAS","UTAH":"UTA"}
def canon(v): return ALIAS.get(v,v)
def day_of(t): return stamp(t).astimezone(ET).date().isoformat()
def row_id(day,h,a): return f"{day}:{canon(a)}@{canon(h)}"
def num(x):
    try:
        f=float(x)
        return f if math.isfinite(f) else None
    except (ValueError,TypeError): return None
def game_state(events):
    out={}
    for e in events:
        try:
            c=e["competitions"][0]
            clubs={x["homeAway"]:(team(x["team"]["displayName"]),num(x.get("score"))) for x in c["competitors"]}
            h,a=clubs["home"],clubs["away"]
            start=e["date"]; k=row_id(day_of(start),h[0],a[0])
            state=e["status"]["type"]
            cancelled=state.get("name") in {"STATUS_CANCELED","STATUS_CANCELLED"}
            if not h[0] or not a[0]: continue
            out[k]=dict(id=e["id"],start=start,state=state["state"],home=h[0],away=a[0],hp=h[1],ap=a[1],
                        cancelled=cancelled,neutral_site=c.get("neutralSite") is True,
                        final=bool(state.get("completed")) and state["state"]=="post"
                        and None not in (h[1],a[1]) and h[1]!=a[1])
        except (KeyError,IndexError,TypeError,ValueError): continue
    return out
