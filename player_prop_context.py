"""Display-only player prop history. Not imported by models, simulators, or pickers."""
from collections import defaultdict
from datetime import date, timedelta
from math import isfinite

from player_history import STAT, norm
from pregame_guard import BUFFER, dt, phase_ok
from prop_quote import prop_quote
from sources import canon

_GROUPS = {
    ("PTS",): ("points",), ("REB",): ("rebounds",), ("AST",): ("assists",),
    ("3PM",): ("threes", "3-pointers made", "three pointers made"),
    ("STL",): ("steals",), ("BLK",): ("blocks",), ("TO",): ("turnovers",),
    ("3PA",): ("3-pointers attempted",), ("FGM",): ("field goals made",),
    ("FTM",): ("free throws made",), ("FTA",): ("free throws attempted",),
    ("PTS","REB"): ("pts + reb", "points + rebounds"),
    ("PTS","AST"): ("pts + ast", "points + assists"),
    ("REB","AST"): ("reb + ast", "rebounds + assists"),
    ("PTS","REB","AST"): ("pts + reb + ast", "pts + rebs + asts", "points + rebounds + assists", "PRA"),
    ("STL","BLK"): ("blocks + steals", "steals + blocks"),
    ("DD",): ("to record a double double", "double double"),
    ("TD",): ("to record a triple double", "triple double"),
}
MARKETS = {norm(x): cols for cols, aliases in _GROUPS.items() for x in aliases}
SUPPLEMENTAL_SOURCE = "https://thedropcoverage.com/api"

def number(x):
    return type(x) in (int, float) and isfinite(x)

def stamp(x):
    try:
        return dt(x)
    except (ValueError, TypeError, AttributeError):
        return None

def actual(row, columns):
    values = [row.get(k) for k in columns]
    return sum(values) if all(number(v) and v >= 0 for v in values) else None

def record(values):
    out = dict(over=0, under=0, push=0)
    for value, line in values:
        out["over" if value > line else "under" if value < line else "push"] += 1
    return out

class PlayerPropContext:
    def __init__(self, players, teams, logs, schedule, archives):
        # Resolve by stable identity. If normalized aliases collide, fail closed.
        self.season = defaultdict(list)
        self.posted = defaultdict(list)
        self.names = defaultdict(set)
        self.team_names = defaultdict(set)
        event_players = defaultdict(lambda: defaultdict(list))
        players = {x["player_id"]: x["name"] for x in players if x.get("name")}
        teams = {x["team_id"]: canon(x["nba_abbrev"]) for x in teams}
        gids = set()
        self.through = None
        for row in logs:
            d, gid, pid = row.get("game_date"), row.get("game_id"), row.get("player_id")
            club, opponent = teams.get(row.get("team_id")), teams.get(row.get("opp_team_id"))
            if (type(d) is not date or not isinstance(gid, str) or not gid.startswith("002")
                    or not number(row.get("min")) or row["min"] <= 0 or pid not in players
                    or not club or not opponent or club == opponent or type(row.get("home")) is not bool
                    or (gid, pid) in gids):
                continue
            gids.add((gid,pid))
            name = norm(players[pid])
            key = f"{d}:{opponent}@{club}" if row["home"] else f"{d}:{club}@{opponent}"
            stats = {v:row.get(k) for k,v in STAT.items()}
            self.names[name].add(pid)
            self.team_names[(club,name)].add(pid)
            self.season[pid].append((d, stats))
            event_players[key][(club,name)].append((pid,stats))
            self.through = max(self.through or d, d)
        self.archive_available = bool(archives)
        for event, snapshots in archives.items():
            g=schedule.get(event,{})
            listed=stamp(g.get("start"))
            if (g.get("final") is not True or g.get("cancelled") or not listed
                    or event.split(":")[-1] != f"{g.get('away')}@{g.get('home')}"
                    or not isinstance(snapshots,list)):
                continue
            matched=event_players.get(event,{})
            # A pending or partial external box is not a grader.
            totals=defaultdict(float)
            for (team,_), rows in matched.items():
                for _, stats in rows:
                    if number(stats.get("PTS")): totals[team]+=stats["PTS"]
            if any(team not in totals or totals[team] != g.get(score)
                   for team,score in ((g["home"],"hp"),(g["away"],"ap"))):
                continue
            last={}
            for snap in sorted(snapshots,key=lambda x:str(x.get("seen",""))):
                seen=stamp(snap.get("observed_at_utc") or snap.get("seen"))
                starts=[x for x in (listed,stamp(snap.get("start")),stamp(snap.get("tip"))) if x]
                supplemental=(snap.get("record_type")=="PREGAME_SOURCE_OBSERVATION"
                              and snap.get("source")==SUPPLEMENTAL_SOURCE)
                primary=(snap.get("book")=="draftkings" and snap.get("record_type")=="PREGAME_CAPTURE")
                cutoff=min(starts)-BUFFER if supplemental else min(starts)
                if (not (primary or supplemental)
                        or not phase_ok(snap) or not seen or not seen<cutoff
                        or not isinstance(snap.get("rows"),list)):
                    continue
                groups=defaultdict(list)
                for row in snap["rows"]:
                    cols=MARKETS.get(norm(str(row.get("market") or "")))
                    name=norm(str(row.get("player") or ""))
                    club=row.get("team")
                    if (cols is None or (club,name) not in matched or len(matched[(club,name)])!=1
                            or row.get("book",None if supplemental else "draftkings")!="draftkings"
                            or (supplemental and row.get("source")!=SUPPLEMENTAL_SOURCE) or not phase_ok(row)
                            or not number(row.get("line")) or row["line"]<0):
                        continue
                    groups[(club,name,cols)].append(row)
                for (club,name,cols), offers in groups.items():
                    # Unknown main: a single visible threshold only, never choose by price.
                    # Explicit mains are preferred and known alts never score.
                    mains=[r for r in offers if r.get("is_main_line") is True and r.get("line_type_source")=="provider_market_key"]
                    pool=mains or offers
                    if len({r["line"] for r in pool})!=1:
                        continue
                    pair=set()
                    for row in pool:
                        label=str(row.get("variant") or "").lower()
                        if row.get("is_main_line") is False or "alt" in label or "milestone" in label:
                            continue
                        src=stamp(row.get("quote_time_utc") or row.get("source_snapshot_at_utc") or row.get("quote")
                                  or snap.get("source_snapshot_at_utc") or snap.get("quote"))
                        rowseen=stamp(row.get("observed_at_utc")) or seen
                        # Supplemental snapshots have an observation time, not a native book quote time.
                        if (not rowseen <= seen or not rowseen<cutoff
                                or (src is None and not supplemental) or (src is not None and src>rowseen)):
                            continue
                        prices=prop_quote(row.get("prices") or {})
                        if row.get("is_two_way") is False or not prices["is_two_way"]:
                            continue
                        pair.add((row["line"],prices["prices"]["O"],prices["prices"]["U"]))
                    if len(pair)==1:
                        pid,stats=matched[(club,name)][0]
                        value=actual(stats,cols)
                        if value is not None:
                            key=(pid,cols)
                            rank=(primary,bool(mains),seen)
                            if key not in last or rank >= last[key][0]:
                                last[key]=(rank,value,next(iter(pair))[0])
            for key,(_,value,line) in last.items():
                self.posted[key].append((date.fromisoformat(event[:10]),value,line))

    def annotate(self, row, day):
        cols=MARKETS.get(norm(str(row.get("market") or "")))
        line=row.get("line")
        name=norm(str(row.get("player") or ""))
        ids=self.team_names.get((row.get("team"),name)) or self.names.get(name,set())
        if not cols or not number(line) or len(ids)!=1:
            return {"season":None,"posted":None}
        pid=next(iter(ids))
        values=((actual(stats,cols),line) for d,stats in self.season[pid] if d<day)
        posted=self.posted[(pid,cols)]
        return dict(season=record((v,l) for v,l in values if v is not None),
                    posted=record((v,l) for d,v,l in posted if d<day) if self.archive_available else None)

def collect_context(today, schedule, directory, reader):
    season=today.year+(today.month>=7)
    players=reader("player_seasons",season,["player_id","name"])
    teams=reader("team_seasons",season,["team_id","nba_abbrev"])
    logs=reader("player_game_logs",season,["team_id","game_id","player_id","game_date","opp_team_id","home",*STAT])
    archives={}
    import json
    for archive in (directory, directory.with_name("supplemental_props")):
        for f in sorted(archive.glob("????-??-??.json")):
            try:
                day=date.fromisoformat(f.stem)
                if not date(season-1,7,1)<=day<date(season,7,1):continue
                table=json.loads(f.read_text())
                if not isinstance(table,dict):continue
                for event,snapshots in table.items():
                    if event[:10]==f.stem and isinstance(snapshots,list):
                        archives.setdefault(event,[]).extend(s for s in snapshots if isinstance(s,dict))
            except (OSError,ValueError):
                continue
    return PlayerPropContext(players,teams,logs,schedule,archives)
