"""PULSE NFL Props: primary-source, point-in-time volume and efficiency sandbox.

No betting actions. No odds-derived inputs in the independent simulation.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

VERSION = "PULSE NFL Player Prop Challenger v0.1"
EAST = ZoneInfo("America/New_York")
SHARP = {"pinnacle", "circa", "circasports", "bookmaker"}
TEAM_ALIAS = {"JAC":"JAX", "LAR":"LA", "LV":"LV", "OAK":"LV", "SD":"LAC", "WSH":"WAS"}
VOL = ["attempts", "carries", "targets"]
COLS = ["attempts", "passing_yards", "carries", "rushing_yards",
        "targets", "receptions", "receiving_yards"]
MARKETS = dict(zip(COLS, [
    "Passing Attempts","Passing Yards","Rushing Attempts","Rushing Yards",
    "Targets","Receptions","Receiving Yards"]))
COUNT_MARKETS = {"Passing Attempts","Rushing Attempts","Targets","Receptions"}
POSITIONS = {"QB","RB","FB","WR","TE"}
TEAM_PRIOR = np.array([34.,27.,31.])
PLAYER_PRIOR = np.array([6.9,4.25,.64,10.8])  # pass Y/A, rush Y/A, catch %, yards/catch
PLAYER_COLS = ["game_id","player_id","player_display_name","team","position",*COLS]
GAME_COLS = ["game_id","season","week","gameday","gametime","away_team","home_team","away_score","home_score"]


def canonical_team(team):
    return TEAM_ALIAS.get(str(team).upper(), str(team).upper())


def timestamp(x):
    try:
        out = datetime.fromisoformat(str(x).replace("Z","+00:00"))
        return out.astimezone(timezone.utc) if out.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def kickoff(day, local):
    if pd.isna(local):
        return None
    return datetime.fromisoformat(f"{day}T{local}").replace(tzinfo=EAST).astimezone(timezone.utc)


def price_implied(a):
    if type(a) not in (float,int) or not math.isfinite(a) or abs(a)<100:
        return None
    return (-a)/(-a+100) if a<0 else 100/(a+100)


def odds_panels(records, event, player_id, market, line, tip, cutoff, *, purpose, books_min=2):
    """Median proportional no-vig, only exact paired books and release-safe observations.

    purpose='close' requires a designated closing quote and observation before kickoff.
    purpose='input' requires both timestamps at/before the separately frozen model time.
    """
    offers = {}
    if purpose not in {"input","close"} or type(line) not in (int,float) or not math.isfinite(line):
        return None
    for r in records:
        if (r.get("event_id")!=event or r.get("player_id")!=player_id or
            r.get("market")!=market or r.get("line")!=line or
            r.get("book") not in SHARP or r.get("phase")!="prematch" or
            r.get("verified") is not True or r.get("is_main_line") is not True or
            not r.get("source")):
            continue
        if purpose=="close" and (r.get("is_close") is not True or r.get("close_verified") is not True):
            continue
        q,seen = timestamp(r.get("quoted_at")),timestamp(r.get("observed_at"))
        if not q or not seen or not q<=seen<tip or seen>cutoff:
            continue
        o,u = price_implied(r.get("over_american")),price_implied(r.get("under_american"))
        if o is None or u is None:
            continue
        key="circa" if r["book"]=="circasports" else r["book"]
        val=(seen,q,o/(o+u))
        if key not in offers or val[:2]>offers[key][:2]:
            offers[key]=val
        elif val[:2]==offers[key][:2] and offers[key][2] is not None and abs(val[2]-offers[key][2])>1e-10:
            offers[key]=(seen,q,None) if offers[key][2] is not None else offers[key]
    clean={k:v for k,v in offers.items() if v[2] is not None}
    if len(clean)<books_min:
        return None
    return dict(p_over=float(np.median([v[2] for v in clean.values()])),
                books=sorted(clean),observed_at=max(v[0] for v in clean.values()).isoformat())


def selection_probabilities(draws, line, market_prior=None, weight=.60):
    """Sharp probabilities are conditional on a non-push. Preserve model push mass."""
    a=np.asarray(draws)
    p_o,p_u,p_push=[float(np.mean(z)) for z in (a>line,a<line,a==line)]
    o=dict(p_over=p_o,p_under=p_u,p_push=p_push,market_p_over=None,blend_p_over=None,blend_p_under=None)
    if market_prior is not None and p_o+p_u>0:
        pr=np.clip(p_o/(p_o+p_u),.002,.998); mk=np.clip(market_prior["p_over"],.002,.998)
        logit=lambda p:math.log(p/(1-p))
        blended=1/(1+math.exp(-((1-weight)*logit(pr)+weight*logit(mk))))
        o.update(market_p_over=market_prior["p_over"],blend_p_over=blended*(1-p_push),
                 blend_p_under=(1-blended)*(1-p_push))
    return o


def load(games_path, players_paths):
    games=pd.read_csv(games_path,usecols=GAME_COLS)
    games=games[games["season"]>=2025].copy()
    for side in ("away","home"):games[side+"_team"]=games[side+"_team"].map(canonical_team)
    games["tip"]=[kickoff(d,t) for d,t in zip(games.gameday,games.gametime)]
    games=games.dropna(subset=["tip"]).sort_values(["tip","game_id"])
    games["final"]=games.home_score.notna()&games.away_score.notna()
    players=pd.concat((pd.read_csv(p,usecols=PLAYER_COLS,dtype={"player_id":str}) for p in players_paths),
                      ignore_index=True)
    players=players.dropna(subset=["player_id","player_display_name"]).drop_duplicates(["game_id","player_id"])
    players["team"]=players.team.map(canonical_team)
    players[COLS]=players[COLS].fillna(0)
    players=players.merge(games[["game_id","season","week","tip","home_team","away_team","final"]],
                         on="game_id",validate="many_to_one")
    players=players[players.final].copy()
    players=players[(players.team==players.home_team)|(players.team==players.away_team)]
    players["against"]=np.where(players.team==players.home_team,players.away_team,players.home_team)
    volume=players.groupby(["game_id","team","against","season","week","tip"], as_index=False)[VOL].sum()
    return games,players,volume


def weighted(a):
    return np.exp2(-np.arange(len(a)-1,-1,-1)/4)


def clip_probs(a):
    return np.clip(a,.001,.999)


def bayes_prop(vol, numerator, denom, weights, prior, pseudo, rng):
    n=float(np.dot(denom,weights)); m=float(np.dot(numerator,weights))
    # Downweight clustered opportunities to avoid spuriously tight game-level shares.
    scale=.30
    ph=rng.beta(prior*pseudo+max(0,m)*scale,(1-prior)*pseudo+max(0,n-m)*scale,len(vol))
    return rng.binomial(vol,clip_probs(ph))


def yrds(vol, numerator, denom, weights, pos, pseudo, rng, floor=-15, ceil=55):
    n=float(np.dot(denom,weights)); m=float(np.dot(numerator,weights))
    mu=(m+pos*pseudo)/(n+pseudo)
    played=denom>0
    hist=numerator[played]/denom[played]
    sample_weights=weights[played]*np.sqrt(denom[played])
    if len(hist)>=3 and float(sample_weights.sum())>0:
        mean=np.average(hist,weights=sample_weights)
        std=float(np.sqrt(np.average((hist-mean)**2,weights=sample_weights)))
    else:
        std=max(1.6,.37*max(1.,mu))
    # Shared game efficiency noise plus event-volume noise; zero volume yields zero yards.
    std=np.clip(.75*std,.65,8)
    y=np.round(vol*mu+rng.standard_t(6,len(vol))*np.sqrt(np.maximum(vol,0))*std +
               rng.normal(0,std*.35,len(vol))*vol)
    return np.clip(y,vol*floor,vol*ceil).astype(int)


def predicted_share(hist, teamhist, key, prior, pseudo):
    w=weighted(hist)
    den=teamhist.set_index("game_id")[key].reindex(hist.game_id).fillna(0).to_numpy(float)
    num=hist[key].to_numpy(float)
    return (float(np.dot(w,num))+prior*pseudo)/(float(np.dot(w,den))+pseudo)


def eligible_volume(hist):
    a,c,t=hist[VOL].to_numpy(float).T
    pos=hist.iloc[-1].position
    return dict(attempts=pos=="QB" and (a>8).sum()>=2,
                carries=(c>0).sum()>=2 and float(c[-5:].mean())>=.8,
                targets=pos!="QB" and (t>0).sum()>=2 and float(t[-5:].mean())>=.7)


def team_opportunities(players, teamhist, team_draw, rng):
    """A shared Dirichlet-multinomial allocation per opportunity type and simulated game."""
    template={"attempts":(0,13.,19.),"carries":(1,10.,16.),"targets":(2,11.,28.)}
    eligible=[(h,eligible_volume(h)) for h in players]
    result={h.iloc[-1].player_id:{} for h in players}
    for k,(index,pseudo,conc) in template.items():
        ids,shares=[],[]
        for h,criteria in eligible:
            if not criteria[k]:
                continue
            r=h.iloc[-1]
            pos=r.position
            prior=.9 if k=="attempts" else (.17 if pos in {"RB","FB"} else .035) if k=="carries" else (.14 if pos=="WR" else .11)
            ids.append(r.player_id)
            shares.append(predicted_share(h,teamhist,k,prior,pseudo))
        if not ids:continue
        shares=np.asarray(shares);shares=shares*min(1.,.99/shares.sum())
        # The remaining share represents unmodeled players and other plausible participants.
        shares=np.append(shares,1-shares.sum())
        pw=rng.dirichlet(np.maximum(.04,shares*conc),size=len(team_draw))
        left=team_draw[:,index].copy()
        for i,pid in enumerate(ids):
            p=np.clip(pw[:,i]/pw[:,i:].sum(axis=1),0,1)
            picked=rng.binomial(left,p)
            result[pid][k]=picked
            left-=picked
    return result


def simulate_one(hist, opportunities, rng):
    cols=hist[COLS].to_numpy(float)
    w=weighted(cols)
    a,py,c,ry,t,r,rey=cols.T
    out={}
    if (sim:=opportunities.get("attempts")) is not None:
        out["attempts"]=sim
        out["passing_yards"]=yrds(sim,py,a,w,PLAYER_PRIOR[0],60,rng,floor=0,ceil=28)
    if (sim:=opportunities.get("carries")) is not None:
        out["carries"]=sim
        out["rushing_yards"]=yrds(sim,ry,c,w,PLAYER_PRIOR[1],28,rng,floor=-12,ceil=21)
    if (sim:=opportunities.get("targets")) is not None:
        catches=bayes_prop(sim,r,t,w,PLAYER_PRIOR[2],16,rng)
        out.update(targets=sim,receptions=catches,
                   receiving_yards=yrds(catches,rey,r,w,PLAYER_PRIOR[3],13,rng))
    return out


def team_trials(teamhist, opphist, draws, rng):
    a=teamhist[VOL].to_numpy(float)
    w=weighted(a)
    raw=(np.sum(a*w[:,None],axis=0)+2*TEAM_PRIOR)/(w.sum()+2)
    if len(opphist):
        b=opphist[VOL].to_numpy(float); ow=weighted(b)
        target=(np.sum(b*ow[:,None],axis=0)+3*TEAM_PRIOR)/(ow.sum()+3)
        raw=.82*raw+.18*target
    idx=rng.choice(len(a),draws,p=w/w.sum())
    res=a[idx]-np.average(a,weights=w,axis=0)
    v=np.round(raw+res+rng.normal(0,[2,2,1.25],(draws,3))).astype(int)
    v=np.clip(v,[12,9,8],[67,52,65])
    v[:,2]=np.minimum(v[:,0],v[:,2])
    return v


def active_candidates(recent, teamhist):
    # Recent box-score appearances, NOT an official active/inactive determination.
    latest=set(teamhist.game_id.tail(3))
    recent=recent[recent.position.isin(POSITIONS)]
    for _,h in recent.groupby("player_id",sort=True):
        if len(h)>=3 and h.game_id.iloc[-1] in latest:
            role=h.iloc[-1].position
            if role=="QB" and (h.tail(4).attempts>8).sum()<2:
                continue
            if (h.tail(5)[VOL].sum(axis=1)>0).sum()>=2:
                yield h.tail(12)


def crps(draws, actual):
    s=np.sort(draws)
    return float(np.mean(np.abs(s-actual))-np.dot(s,2*np.arange(len(s))-len(s)+1)/(len(s)**2))


def receiving_history_profile(histories, player_id, upcoming, enabled):
    """Empirical distribution: one equal-weight observation per prior same-team game."""
    if not (upcoming and enabled):return None
    hist=histories.get(player_id)
    if hist is None or len(hist)<5:return None
    ratings=hist.tail(12)["receiving_yards"].to_numpy(float)
    return ratings if np.isfinite(ratings).all() else None


def run(games,players,volume,asof,season,week,draws,odds,validate=True,receiving_history=False,price_observer=None):
    out={}; evalrows=defaultdict(list); close_eval=defaultdict(list); blend_eval=defaultdict(list)
    odds_key=defaultdict(list)
    for q in odds:
        if isinstance(q,dict):odds_key[(q.get("event_id"),q.get("player_id"),q.get("market"))].append(q)
    future=games[(games.season==season)&(games.week==week)&(~games.final)&(games.tip>asof)]
    evaluation=games[(games.season==season)&(games.week>=5)&(games.week<week)&(games.final)&(games.tip<asof)] if validate else games.iloc[0:0]
    # A final row is not eligible until a conservative 5-hour post-kickoff lag.
    daylags=timedelta(hours=5)
    for g in pd.concat([evaluation,future]).itertuples(index=False):
        holdout=g.final
        # For retrospective evaluation freeze before the first game of that week.
        weekstart=games[(games.season==g.season)&(games.week==g.week)].tip.min()
        cutoff=(weekstart-timedelta(minutes=10) if holdout else min(asof,g.tip-timedelta(minutes=1)))
        p=players[players.tip+daylags<=cutoff].sort_values("tip")
        v=volume[volume.tip+daylags<=cutoff].sort_values("tip")
        rx_p=rx_v=None
        if receiving_history and not holdout:
            # Exactly the researched quote-time constraints: strictly past Eastern dates
            # and at least five hours since historic kickoff (original availability buffer).
            quote_day_start=pd.Timestamp(cutoff).tz_convert(EAST).normalize()
            rx_p=p[p.tip<quote_day_start]
            rx_v=v[v.tip<quote_day_start]
        snap=dict(home=g.home_team,away=g.away_team,kickoff_utc=g.tip.isoformat(),rows=[])
        completed=players[players.game_id==g.game_id].set_index("player_id") if holdout else None
        n=1200 if holdout else draws
        for team,opponent in [(g.home_team,g.away_team),(g.away_team,g.home_team)]:
            teamhist=v[v.team==team].tail(12)
            opphist=v[v.against==opponent].tail(12)
            if len(teamhist)<5:continue
            seed=int.from_bytes(sha256(f"{g.game_id}:{team}".encode()).digest()[:8],"big")
            rng=np.random.default_rng(seed)
            team_draw=team_trials(teamhist,opphist,n,rng)
            candidates=list(active_candidates(p[p.team==team],teamhist))
            opportunities=team_opportunities(candidates,teamhist,team_draw,rng)
            rx_hist={}
            if rx_p is not None:
                rx_team=rx_v[rx_v.team==team].tail(12)
                if len(rx_team)>=5:
                    rx_hist={h.iloc[-1].player_id:h for h in active_candidates(rx_p[rx_p.team==team],rx_team)
                             if eligible_volume(h)["targets"]}
            for hist in candidates:
                row=hist.iloc[-1]
                pid=row.player_id
                model=simulate_one(hist,opportunities[pid],rng)
                for col, draws_sample in model.items():
                    market=MARKETS[col]
                    offers=odds_key[(g.game_id,pid,market)]
                    lines={r["line"] for r in offers if type(r.get("line")) in (int,float) and math.isfinite(r["line"])}
                    def panels(purpose, cutoff):
                        return [(line,px) for line in lines if (px:=odds_panels(offers,g.game_id,pid,market,line,g.tip,cutoff,purpose=purpose))]
                    if holdout:
                        if pid in completed.index and completed.loc[pid,"team"]==team:
                            actual=completed.loc[pid,col]
                            base=hist.tail(5)[col].to_numpy(float)
                            evalrows[market].append((crps(draws_sample,actual),crps(base,actual),
                                        abs(float(np.median(draws_sample))-actual),abs(float(np.median(base))-actual)))
                            close=panels("close",g.tip)
                            if len(close)==1 and actual!=close[0][0]:
                                line,sharp=close[0]; y=float(actual>line)
                                pr=selection_probabilities(draws_sample,line)
                                no_push=1-pr["p_push"]
                                if no_push>0:
                                    close_eval[market].append((y,pr["p_over"]/no_push,sharp["p_over"]))
                                    prior=odds_panels(offers,g.game_id,pid,market,line,g.tip,cutoff,purpose="input")
                                    if prior:
                                        b=selection_probabilities(draws_sample,line,prior)["blend_p_over"]
                                        blend_eval[market].append((y,pr["p_over"]/no_push,sharp["p_over"],b/no_push))
                        continue
                    basis="volume_efficiency_monte_carlo"
                    sample_games=len(hist)
                    if col=="receiving_yards":
                        sample=receiving_history_profile(rx_hist,pid,not holdout,receiving_history)
                        if sample is not None:
                            draws_sample=sample
                            sample_games=len(sample)
                            basis="unweighted_receiving_yards_history_v1"
                    low,mid,high=np.quantile(draws_sample,[.1,.5,.9])
                    rr=dict(player_id=pid,player=row.player_display_name,team=team,position=row.position,
                      market=market,p10=float(low),p50=float(mid),p90=float(high),mean=round(float(np.mean(draws_sample)),3),
                      history_games=sample_games,availability="unverified_conditional_on_play",basis=basis,
                      line=None,p_over=None,p_under=None,p_push=None,market_p_over=None,blend_p_over=None,blend_p_under=None,
                      sharp_books=[],odds_status="projection_only_no_verified_sharp_prop")
                    valid=panels("input",cutoff)
                    if len(valid)==1:
                        line,px=valid[0]
                        rr.update(line=line,sharp_books=px["books"],sharp_observed_at=px["observed_at"],odds_status="paired_sharp_consensus",**selection_probabilities(draws_sample,line,px))
                    if price_observer is not None:
                        price_observer(g,rr,draws_sample)
                    snap["rows"].append(rr)
        if not holdout:out[g.game_id]=snap
    metrics={m:dict(n=len(v),**dict(zip(("crps","baseline_crps","median_mae","baseline_median_mae"),np.round(np.mean(v,axis=0),3).tolist()))) for m,v in sorted(evalrows.items())}
    def probabilities_metrics(group, columns):
        if not group:return None
        a=np.asarray(group); actual=a[:,:1]; prob=a[:,1:]; clipped=np.clip(prob,.0001,.9999)
        brier=np.mean((prob-actual)**2,axis=0)
        logloss=np.mean(-actual*np.log(clipped)-(1-actual)*np.log1p(-clipped),axis=0)
        return dict(n=len(a),brier=dict(zip(columns,np.round(brier,6).tolist())),
                    log_loss=dict(zip(columns,np.round(logloss,6).tolist())))
    close_metrics=probabilities_metrics([r for v in close_eval.values() for r in v],["independent","sharp"])
    blend_metrics=probabilities_metrics([r for v in blend_eval.values() for r in v],["independent","sharp","blend"])
    return dict(version=VERSION,asof_utc=asof.isoformat(),season=season,week=week,draws=draws,games=out,
                validation=dict(scope=f"{season} weeks 5–{week-1}, frozen before first kickoff each week; matching stat-table appearances only",
                    baseline="empirical prior five same-team appearances", proper_score="CRPS by market, lower is better",
                    markets=metrics, games=int(len(evaluation)), strict_sharp_closing_overlap=sum(map(len,close_eval.values())),
                    strict_sharp_brier=close_metrics["brier"] if close_metrics else None,
                    strict_sharp_log_loss=close_metrics["log_loss"] if close_metrics else None,
                    matched_blend_vs_sharp=blend_metrics),
                coverage=dict(sources=["https://github.com/nflverse/nfldata","https://github.com/nflverse/nflverse-data/releases/tag/stats_player"],
                    notes=["Separate player-prop research model; the independent lane uses no odds.",
                    "Joint team opportunity allocation and shrunk per-opportunity efficiency; draws are conditional on playing.",
                    "No verified active roster, route, tracking, or contemporaneous weather inputs; no unverified adjustment.",
                    "NFL game prices are not used as a substitute for sharp player-prop odds.",
                    "Sharp closing-line benchmark requires a separate qualifying archive; no market line is inferred."],
                    historical_player_seasons=sorted(map(int,players.season.unique())),
                    history_through=str(players.tip.max().date()),
                    projection_rows=sum(len(g["rows"]) for g in out.values()),
                    sharp_blended_rows=sum(bool(r["sharp_books"]) for g in out.values() for r in g["rows"])))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--games",type=Path,required=True)
    p.add_argument("--players",nargs="+",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--odds",type=Path)
    p.add_argument("--asof")
    p.add_argument("--season",type=int,default=2026)
    p.add_argument("--week",type=int,default=14)
    p.add_argument("--draws",type=int,default=10000)
    p.add_argument("--no-validation",action="store_true")
    p.add_argument("--receiving-history",action="store_true",
                   help="Opt in to empirical same-team receiving yards for eligible upcoming forecasts only")
    a=p.parse_args()
    asof=timestamp(a.asof) if a.asof else datetime.now(timezone.utc)
    if not asof or a.draws<1000: p.error("timezone-qualified asof and at least 1000 trials required")
    quotes=json.loads(a.odds.read_text()) if a.odds else []
    if not isinstance(quotes,list):p.error("odds input must be a list")
    result=run(*load(a.games,a.players),asof,a.season,a.week,a.draws,quotes,not a.no_validation,receiving_history=a.receiving_history)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,allow_nan=False,separators=(",",":"))+"\n")
    print(result["coverage"]["projection_rows"],"projections;",len(result["games"]),"games;",result["coverage"]["sharp_blended_rows"],"sharp blends")
if __name__=="__main__":
    main()
