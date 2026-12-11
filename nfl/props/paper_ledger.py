"""Forward-only, simulated NFL props ledger. No book, betslip, or wager API."""
from __future__ import annotations
import argparse, base64, gzip, json, math, re, unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from nfl_props import MARKETS, VERSION, load, price_implied, run, selection_probabilities, timestamp

POLICY = "nfl-props-paper-v1"
SOURCE = "DraftKings screen recording"
OUT = {"out", "inactive", "ir", "injured reserve", "reserve injured"}
UNCLEAR = {"questionable", "doubtful", "dnp", "did not participate", "game time decision"}
STARTER = {"starter", "confirmed starter"}
CAPTURE_PHASES = {"first_observed", "pregame_followup", "pregame_645", "pregame_manual", "latest_observed"}
MARKET_COL = {v:k for k,v in MARKETS.items()}
GUARD = timedelta(minutes=2)
MAX_QUOTE_AGE = timedelta(hours=36)

def name_key(s):
    return "".join(c.lower() for c in unicodedata.normalize("NFKD",str(s)) if c.isascii() and c.isalnum())

def num(x):
    return type(x) in (float, int) and math.isfinite(x)

def clock(x):
    try: return timestamp(x)
    except (TypeError,ValueError,AttributeError,OverflowError): return None

def source_ok(source):
    try:
        u=urlsplit(source)
        return u.scheme=="https" and (u.hostname=="nfl.com" or u.hostname.endswith(".nfl.com") or u.hostname.endswith(".com") and u.hostname.removeprefix("www.") in TEAM_SITES)
    except (TypeError,ValueError,AttributeError): return False

TEAM_SITES=set("""azcardinals.com atlantafalcons.com baltimoreravens.com buffalobills.com panthers.com chicagobears.com bengals.com clevelandbrowns.com dallascowboys.com denverbroncos.com detroitlions.com packers.com houstontexans.com colts.com jaguars.com chiefs.com raiders.com chargers.com therams.com miamidolphins.com vikings.com patriots.com neworleanssaints.com giants.com newyorkjets.com philadelphiaeagles.com steelers.com 49ers.com seahawks.com buccaneers.com tennesseetitans.com commanders.com""".split())

def latest_eligibles(rows, g, now):
    groups=defaultdict(list)
    if g.final or now>=g.tip-GUARD:return {}
    for a in rows:
        if not isinstance(a,dict) or a.get("book")!="DraftKings" or a.get("source")!=SOURCE or a.get("phase") not in CAPTURE_PHASES or a.get("period")!="full_game" or a.get("market") not in MARKET_COL:continue
        if a.get("is_main_line") is False or a.get("team") not in {g.home_team,g.away_team}:continue
        obs=clock(a.get("observed_at")); line,o,u=[a.get(k) for k in ("line","over","under")]
        if not obs or not now-MAX_QUOTE_AGE<=obs<=now or obs>=g.tip-GUARD:continue
        if not all(num(x) for x in (line,o,u)) or not (0<=line<=600 and line*2==int(line*2)) or not all(float(x).is_integer() and 100<=abs(x)<=2000 for x in (o,u)):continue
        ident=name_key(a.get("player",""))
        if not ident:continue
        groups[a["team"],ident,a["market"]].append((obs,float(line),int(o),int(u),str(a.get("capture_id") or a["phase"])))
    result={}
    for k,rows in groups.items():
        # A simultaneous alternate or conflicting quote cannot create a ticket.
        latest=max(x[0] for x in rows)
        captures={x[4] for x in rows if x[0]==latest}
        same_capture=[x for x in rows if x[4] in captures and latest-x[0]<=timedelta(minutes=15)]
        distinct={(x[1],x[2],x[3]) for x in same_capture}
        if len(captures)==1 and len(distinct)==1:result[k]=(latest,*next(iter(distinct)))
    return result

def availability(manifest,g,now):
    latest={}
    current_teams=set()
    for card in manifest.get("games",{}).get(g.game_id,{}).get("reports",[]):
        at=clock(card.get("known_at_utc")); seen=clock(card.get("observed_at_utc")) or at
        team=card.get("team"); source=card.get("source")
        if not at or not seen or not at<=seen<=now or team not in (g.home_team,g.away_team) or not source_ok(source):continue
        statuses=card.get("statuses",[])
        if not isinstance(statuses,list):continue
        if at>=g.tip-timedelta(hours=4) and re.search(r"inactiv",urlsplit(source).path,re.I) and any(isinstance(x,dict) and str(x.get("status","")).lower()=="inactive" for x in statuses):
            current_teams.add(team)
        for x in statuses:
            if not isinstance(x,dict):continue
            key=(team,name_key(x.get("player","")))
            status=str(x.get("status","")).strip().lower()
            other=latest.get(key)
            if other is None or at>other[0]:latest[key]=(at,status)
            elif at==other[0] and status!=other[1]:latest[key]=(at,"questionable")
    return current_teams,{k:v[1] for k,v in latest.items()}

def to_profit(x):return x/100 if x>0 else 100/-x

def candidate(quote,p,edge_min=.03):
    _,_,over,under=quote
    o,u,q=[p[f"p_{k}"] for k in ("over","under","push")]
    if not all(num(x) and 0<=x<=1 for x in (o,u,q)) or abs(o+u+q-1)>1e-6 or o+u<=0:return None
    opts=[]
    for side,win,loss,price in (("Over",o,u,over),("Under",u,o,under)):
        hurdle=price_implied(price); edge=win/(o+u)-hurdle; ev=win*to_profit(price)-loss
        if edge>=edge_min and ev>0:opts.append((ev,side,win,price,hurdle,edge,q))
    return max(opts,default=None)

def text_clock(d):return d.isoformat(timespec="microseconds")

def summarize(rows):
    counts={}
    for r in rows:
        for k in ((r["season"],r["week"],r["market"]),(r["season"],0,r["market"])):
            d=counts.setdefault(k,dict(season=k[0],week=k[1] or None,market=k[2],wins=0,losses=0,pushes=0,voids=0,pending=0,unmatched=0,units=0.0))
            d[{"W":"wins","L":"losses","PUSH":"pushes","VOID":"voids","PENDING":"pending","UNMATCHED":"unmatched"}[r["result"]]]+=1
            d["units"]+=r.get("units") or 0
    for d in counts.values():d["units"]=round(d["units"],4)
    return [counts[k] for k in sorted(counts, key=lambda k:(-k[0],-k[1],k[2]))]

def settle(rows,games,players,manifest,now):
    finals={g.game_id:g for g in games.itertuples(index=False) if g.final and g.tip<now}
    played={(x.game_id,x.player_id,x.team):x for x in players.itertuples(index=False)}
    for r in rows:
        g=finals.get(r["event_id"])
        if not g or r["result"] not in {"PENDING","UNMATCHED"}:continue
        k=(r["event_id"],r["player_id"],r["team"])
        x=played.get(k)
        _, sts=availability(manifest,g,g.tip)
        if not x:
            if sts.get((r["team"],name_key(r["player"]))) in OUT:
                r.update(result="VOID",actual=None,units=0)
            elif now-g.tip>timedelta(hours=36):r.update(result="UNMATCHED",actual=None,units=None)
            continue
        value=float(getattr(x,MARKET_COL[r["market"]]))
        if not math.isfinite(value):continue
        if value==r["line"]:r.update(result="PUSH",actual=value,units=0)
        else:
            win=(value>r["line"])==(r["side"]=="Over")
            r.update(result="W" if win else "L",actual=value,units=round(to_profit(r["price"]),6) if win else -1)

def collect(games,players,volume,archive,manifest,now,activated,entries,commit_clock):
    locked={(e["event_id"],e["player_id"],e["market"]) for e in entries}
    schedule={g.game_id:g for g in games.itertuples(index=False)}
    eligible={id:latest_eligibles(rows,schedule[id],now) for id,rows in archive.get("games",{}).items() if id in schedule and schedule[id].tip-GUARD>max(activated,now)}
    adds=[]
    slates=defaultdict(set)
    controls={}
    for id,m in eligible.items():
        if not m:continue
        g=schedule[id]
        teams,sts=availability(manifest,g,now)
        if not {g.home_team,g.away_team}<=teams:continue
        controls[id]=sts
        slates[g.season,g.week].add(id)
    # Stage rows before selection so exact duplicate name mappings never qualify.
    staged=defaultdict(list)
    def see(g,rr,draws):
        q=eligible.get(g.game_id,{}).get((rr["team"],name_key(rr["player"]),rr["market"]))
        if not q:return
        ident=(g.game_id,rr["team"],name_key(rr["player"]),rr["market"])
        p=selection_probabilities(draws,q[1])
        staged[ident].append((g,rr,p,q))
    for (season,week),ids in slates.items():
        run(games[games.game_id.isin(ids)],players,volume,now,season,week,10000,[],False,receiving_history=True,price_observer=see)
    lock_at=commit_clock()
    for values in staged.values():
        if len(values)!=1:continue
        g,r,prob,quote=values[0]
        key=(g.game_id,r["player_id"],r["market"])
        status=controls[g.game_id].get((r["team"],name_key(r["player"])))
        if key in locked or g.tip-GUARD<=lock_at or lock_at<max(now,activated) or r["history_games"]<5 or status in OUT|UNCLEAR:continue
        if r["position"]=="QB" and status not in STARTER:continue
        fit=candidate(quote,prob)
        if fit is None:continue
        ev,side,p,price,hurdle,edge,push=fit
        ob,line,op,up=quote
        adds.append(dict(event_id=g.game_id,season=int(g.season),week=int(g.week),player=r["player"],player_id=r["player_id"],team=r["team"],market=r["market"],line=line,side=side,price=price,over_price=op,under_price=up,book="DraftKings",source=SOURCE,
            observed_at=text_clock(ob),forecast_at=text_clock(now),locked_at=text_clock(lock_at),kickoff_utc=text_clock(g.tip),model=VERSION,basis=r["basis"],p=round(p,8),push_p=round(push,8),break_even=round(hurdle,8),edge=round(edge,8),expected_units=round(ev,8),stake=1.0,result="PENDING",actual=None,units=None,real_wager=False))
        locked.add(key)
    return adds

def main():
    ap=argparse.ArgumentParser()
    for arg in ("games","archive","injuries","ledger"):ap.add_argument("--"+arg,type=Path,required=True)
    ap.add_argument("--players",type=Path,nargs="+",required=True)
    args=ap.parse_args()
    old=json.loads(args.ledger.read_text())
    if old.get("policy")!=POLICY or not all(r.get("real_wager") is False for r in old.get("entries",[])):raise ValueError("Unsupported paper ledger")
    activated=clock(old["enabled_at_utc"])
    now=datetime.now(timezone.utc)
    if not activated or now<activated:return
    games,players,volume=load(args.games,args.players)
    archive=json.loads(gzip.decompress(base64.b64decode(args.archive.read_bytes())))
    injury=json.loads(args.injuries.read_text())
    entries=json.loads(json.dumps(old["entries"]))
    settle(entries,games,players,injury,now)
    entries.extend(collect(games,players,volume,archive,injury,now,activated,entries,lambda:datetime.now(timezone.utc)))
    if entries==old["entries"]:print("No eligible paper ledger change.");return
    result={**old,"updated_at_utc":text_clock(datetime.now(timezone.utc)),"entries":entries,"rankings":summarize(entries)}
    tmp=args.ledger.with_suffix(".tmp");tmp.write_text(json.dumps(result,allow_nan=False,indent=2)+"\n");tmp.replace(args.ledger)
    print(f'{len(entries)} paper entries; simulated only.')

if __name__=="__main__":main()
