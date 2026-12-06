"""Pregame NBA play/box features derived from the llimllib/nba_data mirror.

Only completed pre-date games join by NBA game, team and player IDs. Shot
efficiency is *field-goal points per FGA*, not points per possession. Paint
is NBA play coordinates inside the 16-foot lane (including its lines) and
from the baseline through the 19-foot foul line. Unknown locations, incomplete
game logs or box-score discrepancies do not silently become zeroes. Player
foul breakdowns use explicit on-court event subtypes; ambiguous, technical
and special fouls are separate, not silently assigned to the defense.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from itertools import groupby
from math import isfinite
from urllib.request import Request, urlopen

SOURCE = "https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md"
ORIGIN = "https://basketball-data.billmill.org/nba/stats"
ALIAS = {"BRK":"BKN", "CHO":"CHA", "PHO":"PHX", "NOH":"NOP", "NJN":"BKN"}
ZONES = ("paint", "outside")
EVENT_STATS = ("four_point_plays","offensive_fouls","defensive_fouls","unclassified_fouls","other_fouls")
COUNT = ("ftm","fta",*EVENT_STATS)
COLS = {
    "games": "game_id game_date game_type home_team_id away_team_id",
    "team_seasons": "team_id nba_abbrev",
    "player_seasons": "player_id name",
    "team_game_logs": "game_id team_id pts fga fgm fg3a fg3m fta ftm pf poss",
    "player_game_logs": "game_id team_id player_id min pts fga fgm fg3a fg3m fta ftm pf tov poss ast reb",
    "game_events": ("game_id action_id period time team_id person_id action_type sub_type shot_result "
                    "is_field_goal shot_value x y pts home_score away_score"),
}
BOX_FG = ("fga","fgm","fg3a","fg3m")
DEFENSIVE = frozenset(("shooting","personal","personal take","transition take","defense 3 second","clear path"))
OFFENSIVE = frozenset(("offensive","offensive charge"))
OTHER = frozenset(("technical","double technical","delay technical","hanging technical","flopping"))
FGA_MADE = frozenset(("Made Shot","Missed Shot","Heave"))

def _abbr(value):
    return ALIAS.get(value,value)

def _d(value):
    if type(value) is date:
        return value
    return date.fromisoformat(str(value))

def _valid(n):
    return isinstance(n,(int,float)) and not isinstance(n,bool) and isfinite(n)

def read_table(name, season, columns):
    from pyarrow import BufferReader
    from pyarrow.parquet import read_table as pq
    if name not in COLS:
        raise ValueError("unsupported dataset")
    url = f"{ORIGIN}/{name}/season={int(season)}/data.parquet"
    limit=32*1024*1024
    with urlopen(Request(url,headers={"User-Agent":"PULSE NBA research/1.0"}),timeout=20) as f:
        raw=f.read(limit+1)
    if len(raw)>limit:
        raise ValueError(f"{name} archive exceeds size bound")
    return pq(BufferReader(raw),columns=columns).to_pylist()

def _zone(row):
    if row["shot_value"] == 3:
        return "outside"
    x,y=row["x"],row["y"]
    if row["shot_value"] != 2 or not (_valid(x) and _valid(y) and abs(x)<=260 and -60<=y<=895):
        return None
    return "paint" if abs(x)<=80 and -52.5<=y<=137.5 else "outside"

def _zone_stats(c):
    return {z:{"attempts":c[z,"attempts"],"points":c[z,"points"],
               "points_per_attempt":round(c[z,"points"]/c[z,"attempts"],6) if c[z,"attempts"] else None}
            for z in ZONES}

def _ft_matched(row, candidates):
    """A made three plus its own made and-one FT, not a technical or 3-shot foul."""
    return sum(1 for shot,foul in candidates
               if (shot["team_id"],shot["person_id"]) == (row["team_id"],row["person_id"])
               and foul["team_id"] not in (None,row["team_id"])) == 1

def _ancillary(rows, valid_teams):
    counts=defaultdict(Counter)
    def add(row, key, val=1):
        team,player=row["team_id"],row["person_id"]
        if team in valid_teams:
            counts[team,None][key]+=val
            if player:
                counts[team,player][key]+=val
    for _, group in groupby(rows,key=lambda r:(r["period"],r["time"])):
        candidates=[]; pending=None
        for row in group:
            kind,sub=row["action_type"],(row["sub_type"] or "").lower()
            if row["is_field_goal"] and kind in FGA_MADE:
                made=row["shot_result"]=="Made"
                val=row["shot_value"]
                add(row,"fga")
                add(row,"fgm",int(made))
                if val==3:
                    add(row,"fg3a")
                    add(row,"fg3m",int(made))
                z=_zone(row)
                add(row,(z,"attempts"))
                if made:
                    add(row,(z,"points"),row["pts"])
                pending=row if made and val==3 and row["person_id"] else None
                candidates.clear()
            elif kind=="Foul":
                k=("offensive_fouls" if sub in OFFENSIVE else
                   "defensive_fouls" if sub in DEFENSIVE else
                   "other_fouls" if sub in OTHER else "unclassified_fouls")
                add(row,k)
                if sub=="defense 3 second": add(row,"defense_three_seconds")
                # The shooting foul can follow or precede a made three at the
                # same clock depending on action sequence; NBA normally lists shot first.
                if sub=="shooting" and pending is not None:
                    candidates.append((pending,row))
                else:
                    candidates.clear()
                pending=None
            elif kind=="Free Throw":
                if row["shot_result"] not in ("Made","Missed"):
                    add(row,"ambiguous_ft")
                else:
                    add(row,"fta")
                    made=row["shot_result"]=="Made"
                    add(row,"ftm",int(made))
                    if made and sub=="free throw 1 of 1" and _ft_matched(row,candidates):
                        add(row,"four_point_plays")
                candidates.clear(); pending=None
            elif kind in ("Rebound","Jump Ball","Turnover","Violation","period"):
                candidates.clear(); pending=None
    return counts

def _reconcile(c, box):
    # FTA reconciliation screens out missing shots, retaken attempts, and incomplete data
    # before any four-point-play count (including zero) can be trusted.
    ft_ok=all(_valid(box.get(k)) and c[k]==box[k] for k in ("ftm","fta")) and not c["ambiguous_ft"]
    fg_ok=all(_valid(box.get(k)) and c[k]==box[k] for k in BOX_FG)
    # NBA counts certain technicals/defensive 3-seconds differently in the PF box.
    # Treat exact reconciliation as a confidence flag, not a license to call ambiguity defense.
    core=sum(c[k] for k in ("offensive_fouls","defensive_fouls","unclassified_fouls"))
    pf_ok=_valid(box.get("pf")) and (core==box["pf"] or core-c["defense_three_seconds"]==box["pf"])
    result={k:box.get(k) if _valid(box.get(k)) else None for k in ("ftm","fta")}
    result.update({k:c[k] if (ft_ok and fg_ok if k=="four_point_plays" else pf_ok or k=="other_fouls")
                   else None for k in EVENT_STATS})
    result.update({"offense":_zone_stats(c) if fg_ok and not c[None,"attempts"] else None,
                   "coverage":{"ft_events_verified":ft_ok,"fg_events_verified":fg_ok,
                               "foul_split_verified":pf_ok,"unlocated_attempts":c[None,"attempts"]}})
    return result

def _game(game, plays, team_boxes, player_boxes, team_names, player_names):
    tid=[game.get(k) for k in ("home_team_id","away_team_id")]
    clubs=[team_names.get(t) for t in tid]
    if len(plays)<200 or any(not c for c in clubs) or not all(t in team_boxes for t in tid):
        return None
    clocks=[(p["period"],p["time"]) for p in plays]
    if any(not _valid(t) for _,t in clocks) or len({r["action_id"] for r in plays})!=len(plays):
        return None
    if len(set(clocks))<40 or len({p["period"] for p in plays})<4:
        return None
    if any(plays[-1][k] != team_boxes[t].get("pts")
           for t,k in zip(tid,("home_score","away_score"))):
        return None
    if any(sum(p["pts"] for p in plays if p["team_id"]==t)!=team_boxes[t]["pts"] for t in tid):
        return None
    # Require the terminal period marker; accumulated scores alone need not mean a complete feed.
    if plays[-1]["action_type"]!="period" or (plays[-1]["sub_type"] or "").lower()!="end":
        return None
    c=_ancillary(plays,set(tid))
    teams={}
    for t,club in zip(tid,clubs):
        box=team_boxes[t]
        team={"game_id":game["game_id"],"date":_d(game["game_date"]).isoformat(),
              "team_id":t,"team":club,"home":t==tid[0],
              "points":box["pts"],"possessions":box.get("poss"),"players":{},
              **_reconcile(c[t,None],box)}
        for p in player_boxes.get(t,()):
            ident=p["player_id"]
            if not _valid(p.get("min")) or p["min"]<=0:
                continue
            team["players"][ident]={
                "player_id":ident,"name":player_names.get(ident),"minutes":p["min"],"points":p.get("pts"),
                "fga":p.get("fga"),"turnovers":p.get("tov"),"possessions":p.get("poss"),
                "rebounds":p.get("reb"),"assists":p.get("ast"),
                **_reconcile(c[t,ident],p)}
        teams[club]=team
    home,away=(teams[c] for c in clubs)
    for team,opp in ((home,away),(away,home)):
        team["opponent"]=opp["team"]
        team["defense"]=opp["offense"]
        team["points_allowed"]=opp["points"]
        team["opponent_possessions"]=opp["possessions"]
    return {"id":game["game_id"],"date":home["date"],"teams":teams}

def collect(lookup_day, reader=read_table, seasons=None):
    """Read all current-season archived games strictly before lookup_day; optional additional seasons."""
    lookup_day=_d(lookup_day)
    season=lookup_day.year+(lookup_day.month>=7)
    seasons=sorted(set(seasons or [season]))
    result=[]
    coverage={"source":SOURCE,"eligible":0,"games":0,"years":seasons,"through":None}
    for season in seasons:
        with ThreadPoolExecutor(max_workers=4) as pool:
            req={k:pool.submit(reader,k,season,v.split()) for k,v in COLS.items()}
            raw={k:f.result() for k,f in req.items()}
        tnames={r["team_id"]:_abbr(r["nba_abbrev"]) for r in raw["team_seasons"]}
        pnames={r["player_id"]:r["name"] for r in raw["player_seasons"]}
        eligible={r["game_id"]:r for r in raw["games"]
                  if r["game_type"] in ("regular_season","playoffs")
                  and _d(r["game_date"])<lookup_day and r["game_id"].startswith(("002","004"))}
        coverage["eligible"]+=len(eligible)
        plays=defaultdict(list); teams=defaultdict(dict); players=defaultdict(lambda:defaultdict(list))
        for r in raw["game_events"]:
            if r["game_id"] in eligible:
                plays[r["game_id"]].append(r)
        for r in raw["team_game_logs"]:
            if r["game_id"] in eligible:
                teams[r["game_id"]][r["team_id"]]=r
        for r in raw["player_game_logs"]:
            if r["game_id"] in eligible:
                players[r["game_id"]][r["team_id"]].append(r)
        for ident,g in eligible.items():
            row=_game(g,sorted(plays[ident],key=lambda r:r["action_id"]),teams[ident],players[ident],tnames,pnames)
            if row:
                result.append(row)
    result.sort(key=lambda r:(r["date"],r["id"]))
    coverage.update(games=len(result),through=result[-1]["date"] if result else None,
                    paint_team_games=sum(r["offense"] is not None for g in result for r in g["teams"].values()))
    return result,coverage

def _sum_zone(rows,field,z):
    use=[r[field][z] for r in rows if r.get(field) is not None]
    attempts=sum(r["attempts"] for r in use)
    points=sum(r["points"] for r in use)
    return {"games": len(use),"attempts":attempts,"points":points,
            "points_per_attempt":round(points/attempts,6) if attempts else None}

def _averages(rows,keys):
    out={}
    for k in keys:
        vals=[r[k] for r in rows if _valid(r.get(k))]
        total=sum(vals)
        out[k]={"games":len(vals),"total":total if vals else None,
                "per_game":round(total/len(vals),6) if vals else None}
    return out

def for_game(collected, day):
    """Return pre-day season-to-date analyses, keyed by canonical NBA abbreviation."""
    day=_d(day)
    teams=defaultdict(list)
    for game in collected:
        prior=_d(game["date"])
        if not (date(day.year-(day.month<7),7,1)<=prior<day):
            continue
        for club,r in game["teams"].items():
            teams[club].append(r)
    ans={}
    for club,rows in teams.items():
        p=defaultdict(list)
        for r in rows:
            for ident,v in r["players"].items():
                p[ident].append(v)
        ans[club]={"games":len(rows),"per_game":rows,
                   "offense":{z:_sum_zone(rows,"offense",z) for z in ZONES},
                   "defense":{z:_sum_zone(rows,"defense",z) for z in ZONES},
                   "averages":_averages(rows,COUNT),
                   "players":{ident:{"name":v[-1]["name"],"games":len(v),"averages":_averages(v,COUNT),
                                     "offense":{z:_sum_zone(v,"offense",z) for z in ZONES}}
                              for ident,v in p.items()}}
    return ans
