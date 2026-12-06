"""Completed regular season NBA box scores for the separate public simulator."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date,timedelta
from urllib.request import Request,urlopen
import re,unicodedata
from sources import canon
ORIGIN="https://basketball-data.billmill.org/nba/stats"
STAT={"min":"MIN","pts":"PTS","reb":"REB","ast":"AST","fg3m":"3PM","fg3a":"3PA","stl":"STL","blk":"BLK","tov":"TO","fgm":"FGM","ftm":"FTM","fta":"FTA","dd2":"DD","td3":"TD"}

def norm(s):return re.sub(r"[^a-z0-9]","",unicodedata.normalize("NFKD",s).encode("ascii","ignore").decode().lower())
def read_table(dataset,season,cols):
    from pyarrow import BufferReader
    from pyarrow.parquet import read_table as pq
    url=f"{ORIGIN}/{dataset}/season={int(season)}/data.parquet"
    with urlopen(Request(url,headers={"User-Agent":"NBA Research Board/1.0"}),timeout=18) as r:
        payload=r.read(12*1024*1024+1)
    if len(payload)>12*1024*1024:raise ValueError("NBA box file exceeds size limit")
    return pq(BufferReader(payload),columns=cols).to_pylist()
def collect(today,reader=read_table):
    season=today.year+(today.month>=7)
    reqs={"players":("player_seasons",["player_id","name"]),"teams":("team_seasons",["team_id","nba_abbrev"]),
          "logs":("player_game_logs",["team_id","game_id","player_id","game_date",*STAT])}
    with ThreadPoolExecutor(max_workers=3) as ex:
        q={k:ex.submit(reader,n,season,col) for k,(n,col) in reqs.items()}
        data={k:f.result() for k,f in q.items()}
    players={r["player_id"]:norm(r["name"]) for r in data["players"]}
    teams={r["team_id"]:canon(r["nba_abbrev"]) for r in data["teams"]}
    bins=defaultdict(list); last=None
    floor=today-timedelta(days=80); known=set()
    for r in data["logs"]:
        d=r["game_date"]
        if not isinstance(d,date) or not floor<=d<today or not r["game_id"].startswith(("002","004")) or not (r["min"] or 0)>0:continue
        t,n=teams.get(r["team_id"]),players.get(r["player_id"])
        identity=(r["game_id"],r["player_id"])
        if not t or not n or identity in known:continue
        known.add(identity)
        bins[t,n].append((d,{k:r[f] for f,k in STAT.items() if r[f] is not None}))
        last=max(last,d) if last else d
    return dict(bins),dict(source="https://github.com/llimllib/nba_data",through=last.isoformat() if last else None,eligible=len(known))
def for_game(history,day,clubs):
    result={}
    lineups=defaultdict(lambda: defaultdict(dict))
    for (t,player),v in history.items():
        if t in clubs:
            x=[p for d,p in sorted(v,key=lambda w:w[0],reverse=True) if d<day]
            if x:result.setdefault(t,{})[player]=list(reversed(x[:16]))
            for d, row in v:
                if d<day:lineups[t][d.isoformat()][player]=row
    result["_lineup_games"]={team:dict(games) for team,games in lineups.items()}
    return result
