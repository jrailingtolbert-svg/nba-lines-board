"""Independent completed-game price archive. Never feeds the active board or simulator."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.request import Request,urlopen
from sources import row_id,num,canon
ORIGIN="https://basketball-data.billmill.org/nba"
SOURCE="https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md"
def fetch_table(namespace,table,season,cols):
    from pyarrow import BufferReader
    from pyarrow.parquet import read_table
    uri=f"{ORIGIN}/{namespace}/{table}/season={int(season)}/data.parquet"
    with urlopen(Request(uri,headers={"User-Agent":"NBA Lines Board/1.0"}),timeout=15) as f:payload=f.read(8*1024*1024+1)
    if len(payload)>8*1024*1024:raise ValueError("Archive table too large")
    t=read_table(BufferReader(payload),columns=cols)
    updated=(t.schema.metadata or {}).get(b"updated",b"").decode() or None
    return t.to_pylist(),updated
def book_price(x):
    p=num(x)
    if p is not None and 100<=abs(p)<=100000:return p
def convert(game,rows,retrieved):
    made=[]
    for stage in ("open","close"):
        spread=num(rows[stage+"_spread"])
        total=num(rows[stage+"_total"])
        for key,sides,mkt in [
            ("h2h",[(game["home"],None),(game["away"],None)],"moneyline"),
            ("spreads",[(game["home"],spread),(game["away"],-spread if spread is not None else None)],"spread_odds"),
            ("totals",[("over",total),("under",total)],"odds")]:
            if key=="spreads" and (spread is None or abs(spread)>80):continue
            if key=="totals" and (total is None or not 100<=total<=400):continue
            out=[]
            for (name,line),slot in zip(sides,("over","under") if key=="totals" else ("home","away")):
                price=book_price(rows.get(stage+"_"+slot+"_"+mkt))
                if price is not None:out.append(dict(side=name,line=line,american=price))
            if out:made.append(dict(book="draftkings",market=key,stage=stage,sides=out,archive_updated=retrieved))
    return made
def collect_archive(today,read=fetch_table):
    season=today.year+(today.month>=7)
    spec=list(["open","close"])
    prices=[p+"_"+q for p in spec for q in ("spread","total","home_moneyline","away_moneyline","home_spread_odds","away_spread_odds","over_odds","under_odds")]
    req={"lines":("espn","betting_lines",["provider_id","game_id","home_team_id","away_team_id",*prices]),
         "games":("stats","games",["game_id","game_date","home_team_id","away_team_id"]),
         "teams":("stats","team_seasons",["team_id","nba_abbrev"])}
    with ThreadPoolExecutor(max_workers=3) as x:
        q={k:x.submit(read,n,t,season,cols) for k,(n,t,cols) in req.items()}
        raw={k:f.result() for k,f in q.items()}
    teams={x["team_id"]:canon(x["nba_abbrev"]) for x in raw["teams"][0]}
    games={x["game_id"]:x for x in raw["games"][0]}
    out={};updated=raw["lines"][1]
    for r in raw["lines"][0]:
        if str(r["provider_id"])!="100":continue
        g=games.get(r["game_id"])
        if not g or not isinstance(g.get("game_date"),date) or g["game_date"]>=today:continue
        # Require canonical identity in the completed-game table; never infer home/away from signs.
        if any(g[k]!=r[k] for k in ("home_team_id","away_team_id")):continue
        home,away=teams.get(g["home_team_id"]),teams.get(g["away_team_id"])
        if not home or not away or home==away:continue
        made=convert(dict(home=home,away=away),r,updated)
        if made:out[row_id(g["game_date"].isoformat(),home,away)]=made
    return out,dict(source=SOURCE,count=len(out),upstream_built_at=updated)
