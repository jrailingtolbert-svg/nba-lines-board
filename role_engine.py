"""Experimental price-blind NBA rotation projection. No lineup matching."""
from datetime import date
from math import isfinite

VERSION = "Minutes & Roles v0.1 (experimental)"
OUT = {"out", "inactive", "dnp", "did not play"}
UNCERTAIN = {"questionable", "doubtful", "probable", "game time decision"}
METRICS = ("PTS","REB","AST","3PM","FTA","FTM","TO","STL","BLK","FGA","3PA","FGM","FOUR_POINT_PLAYS","OFFENSIVE_FOULS","DEFENSIVE_FOULS")


def norm(s):
    import re, unicodedata
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s)).lower())


def number(x):
    return isinstance(x, (int,float)) and not isinstance(x, bool) and isfinite(x)


def wt(row, day, half=30):
    return .5 ** ((day - date.fromisoformat(str(row["date"])[:10])).days / half)


def rows_before(rows, day):
    return [r for r in rows if str(r["date"])[:10] < day.isoformat()]


def profile(rows, day, on_b2b=False, cup_stage=None):
    rows = [r for r in rows_before(rows, day) if number(r.get("MIN")) and 0 < r["MIN"] <= 65]
    if not rows:
        return None
    rows.sort(key=lambda r: str(r["date"]), reverse=True)
    def average(dat, k):
        vals = [(r[k], wt(r,day)) for r in dat if number(r.get(k))]
        return sum(v*w for v,w in vals)/sum(w for _,w in vals) if vals else None
    avgmin = average(rows, "MIN")
    recent = average(rows[:6], "MIN")
    minutes = (avgmin*4 + recent*len(rows[:6]))/(4+len(rows[:6]))
    def context_delta(tag, wanted, minimum):
        selected=[r for r in rows if r.get(tag)==wanted]
        other=[r for r in rows if r.get(tag) is not None and r.get(tag)!=wanted]
        if min(len(selected),len(other))<minimum:
            return 0.
        weight = len(selected)/(len(selected)+12)
        return max(-3.,min(3.,(average(selected,"MIN")-average(rows,"MIN"))*weight))
    minutes+=context_delta("back_to_back",True,3) if on_b2b else 0.
    if cup_stage not in (None,"regular","regular_season","not_cup","non_cup"):
        minutes+=context_delta("cup_stage",cup_stage,3)
    def opportunities(r):
        return sum((r[k]*w for k,w in (("FGA",1),("FTA",.44),("TO",1)))) if all(number(r.get(k)) for k in ("FGA","FTA","TO")) else None
    def rate(k):
        obs = [(r[k], r["MIN"], wt(r,day)) for r in rows if number(r.get(k))]
        return (sum(v*w for v,_,w in obs)+0.)/sum(m*w for _,m,w in obs) if obs else None
    use = [(opportunities(r),r["PTS"],r["MIN"],wt(r,day)) for r in rows
           if opportunities(r) is not None and number(r.get("PTS"))]
    used = sum(o*w for o,p,m,w in use)
    played = sum(m*w for o,p,m,w in use)
    points = sum(p*w for o,p,m,w in use)
    use_per_min = used/played if played > 0 and used > 0 else None
    # Weak prior against tiny shooting samples; not league play-type tracking.
    efficiency = (points + 25*1.05)/(used+25) if use_per_min is not None else None
    role = "primary" if minutes >= 27 and (use_per_min or 0) >= .52 else ("rotation" if minutes >= 19 else "bench")
    return dict(minutes=minutes, role=role, games=len(rows), used_per_min=use_per_min,
                efficiency=efficiency, rates={k:rate(k) for k in METRICS},
                historical_per_game={k:round(v,3) if (v:=average(rows,k)) is not None else None for k in METRICS},
                name=rows[0].get("name") or rows[0].get("player_name"), player_id=rows[0].get("player_id"))


def allocate(profiles, removed, on_b2b=False, cup_stage=None):
    pool = {k:v for k,v in profiles.items() if k not in removed}
    if len(pool)<8:
        return None
    # A normal rotation can sustain more starter minutes than its historical blend.
    # Only permit a small redistribution above typical workload for this first test.
    cap = {k:min(42., v["minutes"] + (9 if v["role"]=="bench" else 7)) for k,v in pool.items()}
    if sum(cap.values())<240:
        return None
    strength = {}
    for key,p in pool.items():
        strength[key] = max(1.,p["minutes"])
    remaining=240.
    mins={}
    for _ in range(len(pool)+1):
        if not strength:
            break
        total=sum(strength.values())
        overflow=[k for k,s in strength.items() if remaining*s/total>cap[k]]
        if not overflow:
            mins.update({k:remaining*s/total for k,s in strength.items()})
            break
        for k in overflow:
            mins[k]=cap[k]
            remaining-=cap[k]
            del strength[k]
    ordered=sorted(mins,key=lambda k:(-mins[k],k))
    rounded={k:round(mins[k],2) for k in ordered}
    rounded[ordered[0]]=round(rounded[ordered[0]] + 240-sum(rounded.values()),2)
    result=[]
    for k in ordered:
        p=pool[k]; m=rounded[k]
        est={stat:round(m*r,2) if r is not None else None for stat,r in p["rates"].items()}
        if p["efficiency"] is not None:
            est["PTS"]=round(m*p["used_per_min"]*p["efficiency"],2)
        result.append(dict(key=k,name=p["name"] or k,player_id=p["player_id"],role=p["role"],minutes=m,
                           games=p["games"],points_per_used_play=round(p["efficiency"],3) if p["efficiency"] else None,
                           projected=est, historical_per_game=p["historical_per_game"]))
    return result


def _rating(team, day, metric):
    raw=[(r[metric],wt(r,day,45)) for r in rows_before(team.get("games",[]),day) if number(r.get(metric))]
    return (sum(v*w for v,w in raw)/sum(w for v,w in raw),len(raw)) if raw else (None,0)


def _team(team, listing, day, sit, cup_stage, play):
    names=team.get("current_roster") or team.get("recent_roster") or []
    if isinstance(names,dict):
        names=list(names)
    names={norm(x) for x in names}
    game_by_date={str(g["date"])[:10]:g for g in rows_before(team.get("games",[]),day)}
    pstats={}
    for g in play.get("per_game",[]):
        if str(g.get("date"))[:10] >= day.isoformat(): continue
        for pid, r in (g.get("players") or {}).items():
            pstats[str(g.get("date"))[:10],str(pid)]=r
    detail={"four_point_plays":"FOUR_POINT_PLAYS","offensive_fouls":"OFFENSIVE_FOULS","defensive_fouls":"DEFENSIVE_FOULS"}
    eligible={}
    for k, v in team.get("players",{}).items():
        if norm(k) not in names: continue
        eligible[norm(k)]=[]
        for r in rows_before(v,day):
            gd=str(r["date"])[:10]; g=game_by_date.get(gd,{})
            tracked=pstats.get((gd,str(r.get("player_id"))),{})
            eligible[norm(k)].append({**r, "back_to_back":g.get("back_to_back"),"cup_stage":g.get("cup_stage"),
                 **{key:tracked[raw] for raw,key in detail.items() if number(tracked.get(raw))}})
    profiles={k:p for k,v in eligible.items() if (p:=profile(v,day,on_b2b=team.get("back_to_back"),cup_stage=cup_stage))}
    baseline_profiles={k:p for k,v in eligible.items() if (p:=profile(v,day))}
    reported=listing.get("status") in {"submitted","confirmed_clear"}
    absent={norm(r["player"]):r["player"] for r in listing.get("players",[]) if r.get("player") and (
        str(r.get("status","")).lower() in OUT or (sit and str(r.get("status","")).lower() in UNCERTAIN))}
    b2b=team.get("back_to_back")
    minutes=allocate(profiles,absent,b2b,cup_stage)
    typical=allocate(baseline_profiles,set(),False,cup_stage)
    result=dict(roster_status=team.get("roster_quality") or "inferred_from_recent_appearances",
        injury_status="available" if reported else "not_verified",
        rest_days=team.get("rest_days"),back_to_back=b2b,out=list(absent.values()),
        unprofiled_out=[v for u,v in absent.items() if u not in profiles],
        players=minutes or [],status="supported" if minutes and typical else "thin_rotation_data")
    if typical and minutes:
        points=lambda seq:sum(r["projected"]["PTS"] or 0 for r in seq)
        # Use recent actual workload as the reference, not a hypothetical all-healthy 240.
        # This avoids charging the score for a long-term injury the team already played through.
        dates={str(g["date"])[:10] for g in rows_before(team.get("games",[]),day)}
        weight=sum(.5**((day-date.fromisoformat(d)).days/30) for d in dates)
        actual_minutes={}
        if weight and len(dates)>=5:
            for k in profiles:
                actual_minutes[k]=sum(r["MIN"]*wt(r,day) for r in eligible.get(k,[])
                    if str(r["date"])[:10] in dates and number(r.get("MIN")))/weight
        player_pts=sum((p["efficiency"] or 0)*(p["used_per_min"] or 0)*actual_minutes.get(k,0)
                       for k,p in baseline_profiles.items())
        # Only use delta when in-roster historical minutes explain most of the team's rotation.
        result["rotation_points_delta"]=(round(max(-7,min(7,(points(minutes)-player_pts)*.45)),3)
                                          if 214<=sum(actual_minutes.values())<=249 and reported else None)
        result["bench_minutes"]=round(sum(p["minutes"] for p in minutes if p["role"]=="bench"),2)
        result["bench_points"]=round(sum(p["projected"]["PTS"] or 0 for p in minutes if p["role"]=="bench"),2)
    return result


def matchup(context, day, home, away, listings=None, play=None, neutral=False):
    if isinstance(day,str):
        day=date.fromisoformat(day)
    play=play or {}
    listings=listings or {}
    data=context.get("teams",{})
    stage=context.get("cup_stage")
    if any(k not in data for k in (home,away)):
        return dict(version=VERSION,status="missing_team_history",cases=[])
    uncertain=any(str(r.get("status","")).lower() in UNCERTAIN for t in (home,away) for r in listings.get(t,{}).get("players",[]))
    ratings={t:{k:_rating(data[t],day,k) for k in ("points","opp_points","possessions","off_rating","def_rating")} for t in (home,away)}
    z={}
    for t,o in ((home,away),(away,home)):
        expected=[]; attempts=[]
        for k in ("paint","outside"):
            a=play.get(t,{}).get("offense",{}).get(k,{})
            b=play.get(o,{}).get("defense",{}).get(k,{})
            x,y=a.get("points_per_attempt"),b.get("points_per_attempt")
            n,m=a.get("attempts",0),b.get("attempts",0)
            if number(x) and number(y) and number(n) and number(m) and min(n,m)>=50:
                expected.append((x+y)/2); attempts.append(n)
            else:
                expected.append(None); attempts.append(0)
        z[t]=dict(paint=expected[0],outside=expected[1],attempt_samples=attempts)
    cases=[]
    for sit in ([False,True] if uncertain else [False]):
        teams={t:_team(data[t],listings.get(t,{}),day,sit,stage,play.get(t,{})) for t in (home,away)}
        expected=[]
        for t,o in ((home,away),(away,home)):
            r,q=ratings[t],ratings[o]
            off,defense=r["off_rating"][0],q["def_rating"][0]
            pace1,pace2=r["possessions"][0],q["possessions"][0]
            if min(r["off_rating"][1],q["def_rating"][1],r["possessions"][1],q["possessions"][1])>=5 and all(v is not None for v in (off,defense,pace1,pace2)):
                pts=(off+defense)/2*(pace1+pace2)/2/100
            elif min(r["points"][1],q["opp_points"][1])>=5:
                pts=(r["points"][0]+q["opp_points"][0])/2
            else:
                expected.append(None); continue
            delta=teams[t].get("rotation_points_delta")
            # Centered zone adjustment: relative to own observed shot efficiency,
            # lightly shrunk because team defense is already in the baseline.
            zone_adj=0.
            for i,k in enumerate(("paint","outside")):
                own=play.get(t,{}).get("offense",{}).get(k,{})
                v=z[t][k]
                games=play.get(t,{}).get("games")
                if v is not None and number(games) and games>=5 and number(own.get("points_per_attempt")):
                    zone_adj+=(v-own["points_per_attempt"])*z[t]["attempt_samples"][i]/games*.2
            expected.append(round(pts+(delta or 0)+max(-3,min(3,zone_adj))+(0 if neutral else (1 if t==home else -1)),3))
        cases.append(dict(mode=("uncertain_sit" if sit else "uncertain_play") if uncertain else "confirmed_statuses",
            teams=teams, expected_points={home:expected[0],away:expected[1]},
            status="supported" if all(v is not None for v in expected) else "unpriced"))
    return dict(version=VERSION,status="experimental",cases=cases,team_ratings=ratings,zones=z,cup_stage=stage,
        zone_coverage={t:play.get(t,{}).get("games",0) for t in (home,away)},
        play_context={t:{k:v for k,v in play.get(t,{}).items() if k not in {"players","per_game"}} for t in (home,away)},
        possession_basis="box score estimated possessions",
        cup_policy="Measured separately; no assumed boost", cutoff=day.isoformat())


def score_draws(mean_home,mean_away,rng,n,margin_sd=13,total_sd=19):
    """Generate coherent integer final scores with no ties. Defaults uncalibrated."""
    result=[]
    for _ in range(n):
        total=rng.gauss(mean_home+mean_away,total_sd)
        margin=rng.gauss(mean_home-mean_away,margin_sd)
        home=max(0,round((total+margin)/2))
        away=max(0,round((total-margin)/2))
        if home==away:
            if rng.random()<.5:home+=1
            else:away+=1
        result.append((home,away))
    return result

def with_draws(result, home, away, n, seed=95, spread=None, total=None):
    """Return role scenario distributions without altering any primary forecast."""
    import random
    for case in result.get("cases",[]):
        a=case["expected_points"]
        if not all(number(a.get(t)) for t in (home,away)):
            continue
        scores=score_draws(a[home],a[away],random.Random(seed),n)
        margins=sorted(h-v for h,v in scores)
        totals=sorted(h+v for h,v in scores)
        band=lambda v:[v[int(.1*(len(v)-1))],v[int(.9*(len(v)-1))]]
        score=dict(home_win=round(sum(x>0 for x in margins)/n,6), total_range=band(totals),
            home_margin_range=band(margins), total_mean=round(sum(totals)/n,2))
        def compare(values, line):
            hi=sum(x>line for x in values); lo=sum(x<line for x in values)
            return dict(above=round(hi/n,6),below=round(lo/n,6),push=round((n-hi-lo)/n,6))
        if number(spread):score["home_spread"]=compare(margins,-spread)
        if number(total):score["total"]=compare(totals,total)
        case["score"]=score
    return result

def player_prop_draws(roster_player, history, day, rng, n):
    """Resample joint per-minute stat residuals, using the same minutes draw across markets."""
    if isinstance(day,str):
        day=date.fromisoformat(day)
    special=("DD","TD")
    keys=[k for k in METRICS if roster_player["projected"].get(k) is not None]
    fully=("PTS","REB","AST","STL","BLK")
    rows=[r for r in rows_before(history,day) if number(r.get("MIN")) and r["MIN"]>=8]
    if len(rows)<8:
        return []
    m=roster_player["minutes"]
    rates={k:[r[k]/r["MIN"] for r in rows if number(r.get(k))] for k in keys}
    rates={k:sum(v)/len(v) for k,v in rates.items() if len(v)>=8}
    if not rates:
        return []
    out=[]
    picks=rng.choices(rows,weights=[wt(r,day) for r in rows],k=n)
    for r in picks:
        workload=max(0,min(48,m+(r["MIN"]-sum(v["MIN"] for v in rows)/len(rows))*.55))
        draw={k:max(0,round(workload*(roster_player["projected"][k]/max(1,m)+(r[k]/r["MIN"]-avg))))
              for k,avg in rates.items() if number(r.get(k))}
        if all(k in draw for k in fully):
            count=sum(draw[k]>=10 for k in fully)
            draw[special[0]]=int(count>=2);draw[special[1]]=int(count>=3)
        out.append(draw)
    return out
