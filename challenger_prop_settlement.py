"""Verify non-participation; a missing box or rounded-zero minute row is not proof."""
from collections import defaultdict
import re

from player_history import norm
from pregame_guard import dt
from sources import canon

REPORT = re.compile(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_[^/?#]+\.pdf")


def confirmed_dnp(doc, game, bulletins=()):
    """Return {(canonical team, normalized exact name): evidence} for a final game."""
    gid=str(game.get("id",""))
    try:
        header=doc["header"]
        c=header["competitions"][0]
        if (not gid.isdigit() or str(c["id"])!=gid or c["status"]["type"]["completed"] is not True
                or c["status"]["type"]["state"]!="post" or game.get("final") is not True):
            return {}
        points={}
        for club in c["competitors"]:
            venue=club["homeAway"]
            if venue not in ("home","away") or canon(club["team"]["abbreviation"])!=game.get(venue):
                return {}
            pts=int(club["score"])
            if pts!=game["hp" if venue=="home" else "ap"]:
                return {}
            points[game[venue]]=pts
        if len(points)!=2:
            return {}
        played_ids={str(p["athlete"]["id"]) for play in doc.get("plays",[]) for p in play.get("participants",[])
                    if (p.get("athlete") or {}).get("id")}
        has_plays=bool(doc.get("plays")) and bool(played_ids)
        source=f"https://www.espn.com/nba/boxscore/_/gameId/{gid}"
        teams_seen=set()
        out={}
        for club in doc["boxscore"]["players"]:
            t=canon(club["team"]["abbreviation"])
            if t not in points or t in teams_seen:
                return {}
            teams_seen.add(t)
            rows=defaultdict(list)
            scored=0
            played=0
            for block in club["statistics"]:
                labels=block["labels"]
                if not all(x in labels for x in ("MIN","PTS","REB","AST")):
                    continue
                for r in block["athletes"]:
                    a=r["athlete"]
                    key=norm(a["displayName"])
                    if not key or not a.get("id"):
                        continue
                    stat=dict(zip(labels,r.get("stats",[])))
                    on_floor=str(a["id"]) in played_ids
                    # A literal integer "0" can be rounded. Only exact clock zero plus
                    # an empty counting line and no play-by-play participation qualifies.
                    zeros=(has_plays and stat.get("MIN")=="0:00" and
                           all(stat.get(k) in (0,"0") for k in ("PTS","REB","AST","STL","BLK","TO","PF")))
                    explicit=(r.get("didNotPlay") is True and not stat)
                    dnp=(explicit or zeros) and not on_floor
                    rows[key].append((dnp,"final_box_dnp" if explicit else "verified_zero_minutes"))
                    if not dnp and str(stat.get("PTS","")).isdigit():
                        scored+=int(stat["PTS"])
                        played+=1
            for key,evidence in rows.items():
                if len(evidence)==1 and evidence[0][0]:
                    out[t,key]=dict(kind=evidence[0][1],box=source)
            if played<5 or scored!=points[t]:
                continue
            # Some listed-Out players disappear from the box entirely. Require the
            # latest verified pre-tip bulletin for this team AND a complete final box.
            matching=[]
            for b in bulletins:
                try:
                    if (REPORT.fullmatch(b.get("source","")) and
                            dt(b["published_at"])<=dt(b["checked_at"]) and dt(b["published_at"])<dt(game["start"]) and
                            (b.get("teams") or {}).get(t,{}).get("status")=="submitted"):
                        matching.append(b)
                except (ValueError,TypeError,KeyError,AttributeError):
                    continue
            b=max(matching,key=lambda r:dt(r["published_at"]),default=None)
            if b:
                available=defaultdict(list)
                for p in b["teams"][t].get("players",[]):
                    name=p.get("player") or p.get("name")
                    if isinstance(name,str):
                        available[norm(name)].append(p.get("status"))
                for key,status in available.items():
                    if key and key not in rows and status==["Out"]:
                        out[t,key]=dict(kind="pre_tip_out_absent_from_final_box",box=source,bulletin=b["source"])
        return out if teams_seen==set(points) else {}
    except (KeyError,ValueError,TypeError,IndexError,AttributeError):
        return {}
