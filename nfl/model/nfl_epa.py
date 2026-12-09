"""PULSE NFL: price-blind, point-in-time team model; closing prices only for evaluation."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import hashlib
import math
from pathlib import Path
from urllib.request import urlretrieve

import numpy as np
import pandas as pd
from scipy.special import ndtr
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SCHEDULE = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
PBP = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{}.parquet"
SCHEDULE_COLS = ["game_id","season","game_type","week","gameday","gametime","away_team","home_team",
                 "away_score","home_score","location","away_rest","home_rest","div_game","roof"]
PLAY_COLS = ["game_id","play_id","posteam","defteam","play_type","qb_dropback","epa","wp","qtr"]
KINDS = ("pass","rush")
STATS = ("epa","success")
MAX_EPA = 7
HALF_LIFE = 5
PRIOR_GAMES = 2.5
YEAR_RETAIN = .50
ALPHA = 40
MODEL = "PULSE NFL EPA Ridge v1"
SHARP = {"pinnacle","circa","bookmaker"}
ALIASES = {"OAK":"LV","SD":"LAC","STL":"LA","LAR":"LA","JAC":"JAX","WSH":"WAS","WFT":"WAS"}
EPS = 1e-8

def canon(t): return ALIASES.get(t,t)

def fetch(url, path):
    tmp=path.with_suffix(path.suffix+".tmp")
    try:
        urlretrieve(url,tmp)
        if tmp.stat().st_size==0: raise ValueError("empty source")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def load_schedule(path):
    x=pd.read_csv(path,usecols=SCHEDULE_COLS,dtype={"gametime":str})
    x=x[x.game_type.eq("REG")&x.season.ge(2015)].copy()
    if x.game_id.duplicated().any(): raise ValueError("duplicate canonical schedule game IDs")
    # nflverse schedules use Eastern local kickoff time.
    x["kickoff"]=pd.to_datetime(x.gameday+" "+x.gametime,format="%Y-%m-%d %H:%M",errors="coerce").dt.tz_localize(
        "America/New_York",ambiguous="NaT",nonexistent="NaT").dt.tz_convert("UTC")
    x["home_team"]=x.home_team.map(canon)
    x["away_team"]=x.away_team.map(canon)
    return x.sort_values(["gameday","kickoff","game_id"])

def aggregate_plays(path):
    p=pd.read_parquet(path,columns=PLAY_COLS)
    p=p.drop_duplicates(["game_id","play_id"])
    p=p[p.posteam.notna()&p.defteam.notna()&p.epa.notna()].copy()
    p=p[~(p.qtr.eq(4)&((p.wp<.05)|(p.wp>.95)))].copy()
    p["kind"]=np.where(p.qb_dropback.eq(1)|p.play_type.eq("pass"),"pass",np.where(p.play_type.eq("run"),"rush",""))
    p=p[p.kind.ne("")].copy()
    p["success"]=(p.epa>0).astype(float)
    p["epa"]=p.epa.clip(-MAX_EPA,MAX_EPA)
    p[["posteam","defteam"]]=p[["posteam","defteam"]].apply(lambda x:x.map(canon))
    out=p.groupby(["game_id","posteam","defteam","kind"],as_index=False).agg(
        n=("epa","size"),epa=("epa","mean"),success=("success","mean"))
    return out

def phase(r):
    return not str(r.location).lower().startswith("neutral")

def get_number(v,default=0.):
    return float(v) if pd.notna(v) and math.isfinite(float(v)) else default

def team_features(state, team):
    out={}
    for key,prior in metric_priors().items():
        summ,n=state.get((team,key),(0.,0.))
        out[key]=(summ+PRIOR_GAMES*prior)/(n+PRIOR_GAMES)
    return out

def metric_priors():
    # Fixed neutral starting priors, not estimated using holdout outcomes.
    return {f"{s}_{k}_{m}":(0. if m=="epa" else .45)
        for s in ("off","def") for k in KINDS for m in STATS}

def walk_schedule(schedule, aggs, asof):
    # At each date, create ALL predictions before making any updates for the day.
    # Live ratings also gate completed games to days strictly before the frozen as-of date.
    # This conservative holdback avoids dependence on same-day final/ingest timestamps.
    current_day=asof.tz_convert("America/New_York").date().isoformat()
    state={}; prev_year=None
    rows=[]; snapshots={}
    decay=0.5**(1/HALF_LIFE)
    by_game={k:v for k,v in aggs.groupby("game_id",sort=False)}
    def update(team,features):
        for k,v in features.items():
            a,n=state.get((team,k),(0.,0.))
            state[(team,k)]=(a*decay+v,n*decay+1.)
    for day, slate in schedule.groupby("gameday",sort=True):
        year=int(slate.season.iloc[0])
        if prev_year is not None and year!=prev_year:
            state={k:(v[0]*YEAR_RETAIN,v[1]*YEAR_RETAIN) for k,v in state.items()}
        prev_year=year
        pending=[]
        for r in slate.itertuples(index=False):
            if pd.isna(r.kickoff): continue
            h,a=r.home_team,r.away_team
            f_h,f_a=team_features(state,h),team_features(state,a)
            features={}
            for k in KINDS:
                for m in STATS:
                    oh,oa=f_h[f"off_{k}_{m}"],f_a[f"off_{k}_{m}"]
                    dh,da=f_h[f"def_{k}_{m}"],f_a[f"def_{k}_{m}"]
                    # Defensive EPA/success allowed is lower-is-better, so subtract each matchup around its mean.
                    features[f"{k}_{m}_off_diff"]=oh-oa
                    features[f"{k}_{m}_def_allowed_diff"]=da-dh
                    features[f"{k}_{m}_off_sum"]=oh+oa
                    features[f"{k}_{m}_def_allowed_sum"]=dh+da
            hr,ar=(np.clip(get_number(x,7.)-7.,-4.,10.) for x in (r.home_rest,r.away_rest))
            features.update(home_field=int(phase(r)),rest_diff=float(hr-ar),rest_sum=float(hr+ar),
                            division=int(get_number(r.div_game)),fixed_dome=int(str(r.roof).lower()=="dome"))
            final=day<current_day and pd.notna(r.away_score) and pd.notna(r.home_score)
            pred=dict(id=r.game_id,season=int(r.season),week=int(r.week),kickoff_utc=r.kickoff.isoformat(),
                      home=h,away=a,neutral=not phase(r),features=features,home_efficiency=f_h,away_efficiency=f_a)
            if final:
                pred.update(margin=float(r.home_score-r.away_score),total=float(r.home_score+r.away_score))
                rows.append(pred)
                if r.game_id in by_game:
                    pending.append((r,by_game[r.game_id]))
            elif r.kickoff>asof:
                snapshots[r.game_id]=pred
        for r,plays in pending:
            changes=defaultdict(dict)
            for q in plays.itertuples(index=False):
                for s,t in (("off",q.posteam),("def",q.defteam)):
                    for m in STATS:
                        changes[t][f"{s}_{q.kind}_{m}"]=float(getattr(q,m))
            for team, f in changes.items(): update(team,f)
    return rows, list(snapshots.values())

def design(rows, keys=None):
    use=keys or tuple(rows[0]["features"])
    return np.array([[g["features"][k] for k in use] for g in rows],dtype=float),use

def fit(rows):
    x,keys=design(rows)
    model=make_pipeline(StandardScaler(),Ridge(alpha=ALPHA))
    model.fit(x,np.array([[g["margin"],g["total"]] for g in rows]))
    return model,keys

def calibrate(train):
    """Estimate residual scales from forward season-by-season predictions, never from the holdout."""
    residuals=[]
    for year in sorted({r["season"] for r in train})[4:]:
        hist=[r for r in train if r["season"]<year]
        test=[r for r in train if r["season"]==year]
        model,keys=fit(hist)
        residuals.extend(np.array([[r["margin"],r["total"]] for r in test])-model.predict(design(test,keys)[0]))
    arr=np.asarray(residuals,dtype=float)
    if len(arr)<200: raise ValueError("insufficient forward residual data")
    tie=(sum(r["margin"]==0 for r in train)+1)/(len(train)+2)
    return np.sqrt(np.mean(arr**2,axis=0)),float(tie),arr

def forecast(rows,model,keys,sd,tie):
    preds=[]
    if not rows: return preds
    for r,(margin,total) in zip(rows,model.predict(design(rows,keys)[0]),strict=True):
        h=(total+margin)/2
        a=(total-margin)/2
        home=float(ndtr(margin/sd[0]))*(1-tie)
        away=1-home-tie
        z80=1.281551565545
        preds.append({**r,"projected_home":float(h),"projected_away":float(a),"projected_margin":float(margin),
                      "projected_total":float(total),"p_home":home,"p_away":away,"p_tie":tie,
                      "margin_sd":float(sd[0]),"total_sd":float(sd[1]),
                      "margin_p10":float(margin-z80*sd[0]),"margin_p90":float(margin+z80*sd[0]),
                      "total_p10":float(total-z80*sd[1]),"total_p90":float(total+z80*sd[1])})
    return preds

def simulate_scores(game,residuals,draws=5000):
    """Bootstrap paired point errors; simulations reuse the team model, not market odds."""
    seed=int.from_bytes(hashlib.sha256(game["id"].encode()).digest()[:8],"big")
    rng=np.random.default_rng(seed)
    sample=residuals[rng.integers(0,len(residuals),size=draws)]
    raw_margin=game["projected_margin"]+sample[:,0]
    raw_total=game["projected_total"]+sample[:,1]
    home=np.maximum(0,np.rint((raw_total+raw_margin)/2))
    away=np.maximum(0,np.rint((raw_total-raw_margin)/2))
    margin=home-away
    total=home+away
    m=np.quantile(margin,[.10,.50,.90]);t=np.quantile(total,[.10,.50,.90])
    return dict(draws=draws,method="Paired bootstrap of pre-2026 forward residuals around the EPA Ridge forecast.",
                projected_home=float(home.mean()),projected_away=float(away.mean()),p_home=float(np.mean(margin>0)),
                p_away=float(np.mean(margin<0)),p_tie=float(np.mean(margin==0)),
                margin_p10=float(m[0]),margin_p50=float(m[1]),margin_p90=float(m[2]),
                total_p10=float(t[0]),total_p50=float(t[1]),total_p90=float(t[2]))
    
def score(ps,ys):
    if not ys: return None
    p=np.clip(np.asarray(ps),EPS,1-EPS)
    y=np.asarray(ys)
    return dict(n=len(ys),brier=float(np.mean((p-y)**2)),log_loss=float(-np.mean(y*np.log(p)+(1-y)*np.log(1-p))))

def american(v):
    return 100/(v+100) if v>0 else -v/(100-v)

CLOSE_COLUMNS={"game_id","book","market","side","line","american","quote_time_utc","observed_at_utc","is_official_close","phase"}

def conditional_over(mean, width, line):
    if float(line).is_integer():
        # A rounded integer scoreboard can push; evaluate on settled decisions only.
        p_over=float(ndtr((mean-line-.5)/width))
        p_under=float(ndtr((line-.5-mean)/width))
        return p_over/(p_over+p_under)
    return float(ndtr((mean-line)/width))

def sharp_benchmark(path,holdout):
    """Only symmetric, same-capture, official sharp closing pairs. No proxy/consensus fallback."""
    if not path or not path.is_file():
        return dict(status="unavailable",verified_pairs=0, reason="No auditable timestamped sharp closing pairs supplied.",
                    required_books=sorted(SHARP),required_fields=sorted(CLOSE_COLUMNS))
    d=pd.read_csv(path)
    if not CLOSE_COLUMNS.issubset(d.columns): raise ValueError(f"Missing close columns {CLOSE_COLUMNS-set(d.columns)}")
    d.book=d.book.str.lower()
    d.american=pd.to_numeric(d.american,errors="coerce")
    d.line=pd.to_numeric(d.line,errors="coerce")
    for c in ["quote_time_utc","observed_at_utc"]:
        v=d[c].astype(str)
        d[c]=pd.to_datetime(v.where(v.str.contains(r"(?:Z|[+]00:00|[+-]\d{2}:\d{2})$")),errors="coerce",utc=True,format="mixed")
    d=d[d.book.isin(SHARP)&d.is_official_close.astype(str).str.lower().eq("true")
        &d.american.abs().ge(100)&np.isfinite(d.american)
        &d.phase.astype(str).str.lower().isin({"pre","pregame","prematch"})&d.quote_time_utc.notna()&d.observed_at_utc.notna()
        &d.quote_time_utc.le(d.observed_at_utc)]
    by_id={g["id"]:g for g in holdout}
    bins=defaultdict(list); count=0
    for (gid,book,mkt),rows in d.groupby(["game_id","book","market"]):
        if gid not in by_id or mkt not in {"moneyline","spread","total"}: continue
        r=by_id[gid];start=pd.Timestamp(r["kickoff_utc"])
        rows=rows[rows.observed_at_utc<start]
        if rows.empty: continue
        window=rows[rows.observed_at_utc.eq(rows.observed_at_utc.max())]
        if len(window)!=2 or window.quote_time_utc.nunique()!=1: continue
        target,opp=("over","under") if mkt=="total" else ("home","away")
        if set(window.side)!={target,opp}: continue
        x=window[window.side.eq(target)].iloc[0]; z=window[window.side.eq(opp)].iloc[0]
        if mkt!="moneyline" and (not np.isfinite(x.line) or not np.isfinite(z.line)): continue
        if mkt=="moneyline":
            if pd.notna(x.line) or pd.notna(z.line): continue
            p=r["p_home"]/(1-r["p_tie"]); actual=r["margin"]
        elif mkt=="spread":
            if x.line!=-z.line: continue
            p=conditional_over(r["projected_margin"],r["margin_sd"],-x.line);actual=r["margin"]+x.line
        else:
            if x.line!=z.line: continue
            p=conditional_over(r["projected_total"],r["total_sd"],x.line);actual=r["total"]-x.line
        count+=1
        if actual==0: continue
        m=american(x.american); n=american(z.american)
        bins[(book,mkt)].append((p,m/(m+n),int(actual>0)))
    return dict(status="scored" if bins else "unavailable",verified_pairs=count,results=[
        dict(book=book,market=mkt,model=score([a for a,_,_ in xs],[y for _,_,y in xs]),close=score([b for _,b,_ in xs],[y for _,_,y in xs]))
        for (book,mkt),xs in sorted(bins.items())], reason=None if bins else "No qualifying matched decisions.")

def validation(hold, n_train, close_path):
    non_tied=[r for r in hold if r["margin"]!=0]
    score_model=score([r["p_home"]/(1-r["p_tie"]) for r in non_tied],[int(r["margin"]>0) for r in non_tied])
    reliability=[]
    for low in np.arange(0.,1.,.1):
        sel=[r for r in non_tied if low<=r["p_home"]/(1-r["p_tie"])<low+.1]
        if sel:
            reliability.append(dict(low=round(float(low),1),n=len(sel),predicted=float(np.mean([r["p_home"]/(1-r["p_tie"]) for r in sel])),
                                    observed=float(np.mean([r["margin"]>0 for r in sel]))))
    return dict(design="2015–2023 fit; fixed coefficients on 2024–2025 (strictly prior-day team state); tie-excluded binary scoring.",
                n_train=n_train,n_holdout=len(hold),moneyline=score_model,
                margin_mae=float(np.mean([abs(r["projected_margin"]-r["margin"]) for r in hold])),
                total_mae=float(np.mean([abs(r["projected_total"]-r["total"]) for r in hold])),
                reliability=reliability,sharp_close=sharp_benchmark(close_path,hold))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--cache",type=Path,default=Path("cache"))
    p.add_argument("--out",type=Path,default=Path("forecasts.json"))
    p.add_argument("--replay",type=Path)
    p.add_argument("--sharp-closes",type=Path)
    p.add_argument("--injuries",type=Path,help="Official timestamped event-scoped availability manifest for the active slate")
    p.add_argument("--asof")
    p.add_argument("--fetch",action="store_true")
    a=p.parse_args()
    at=pd.Timestamp(a.asof or datetime.now(timezone.utc).isoformat())
    if at.tzinfo is None: raise ValueError("asof must have UTC offset")
    at=at.tz_convert("UTC")
    last=at.year-(at.month<7)
    a.cache.mkdir(parents=True,exist_ok=True)
    sched_path=a.cache/"games.csv"
    if a.fetch: fetch(SCHEDULE,sched_path)
    schedule=load_schedule(sched_path)
    aggs=[]
    pbp_games={}
    with sched_path.open("rb") as f: fingerprints={"schedule":hashlib.file_digest(f,"sha256").hexdigest()}
    for year in range(2015,last+1):
        path=a.cache/f"pbp_{year}.parquet"
        if a.fetch and (year==last or not path.exists()): fetch(PBP.format(year),path)
        with path.open("rb") as f: fingerprints[str(year)]=hashlib.file_digest(f,"sha256").hexdigest()
        t=aggregate_plays(path)
        pbp_games[year]=len(t.game_id.unique())
        aggs.append(t)
    with_epa=set().union(*(set(g.game_id) for g in aggs))
    a_rows,upcoming=walk_schedule(schedule,pd.concat(aggs,ignore_index=True),at)
    train=[r for r in a_rows if 2015<=r["season"]<=2023]
    tests=[r for r in a_rows if r["season"] in (2024,2025)]
    if len(train)<2000 or len(tests)<500 or (sum(r["id"] in with_epa for r in train+tests)/len(train+tests))<.98:
        raise ValueError("incomplete 2015–25 historical corpus")
    past=[r for r in a_rows if r["season"]<last]
    fixed,keys=fit(train);sd,tie,_=calibrate(train)
    hold=forecast(tests,fixed,keys,sd,tie)
    v=validation(hold,len(train),a.sharp_closes)
    active,keys=fit(past); sd,tie,residuals=calibrate(past)
    future=[r for r in upcoming if r["season"]==last]
    next_week=min((r["week"] for r in future),default=None)
    slates=forecast(future,active,keys,sd,tie)
    injury_coverage=None
    if a.injuries is not None:
        from injury_live import apply_slate
        injury_coverage=apply_slate(slates,schedule,at,next_week,a.cache,a.fetch,a.injuries,fetch,canon)
    for game in slates: game["model_scenarios"]=simulate_scores(game,residuals)
    history=[{"id":r["id"],"season":r["season"],"week":r["week"],"kickoff_utc":r["kickoff_utc"],
        "home":r["home"],"away":r["away"],"home_score":int((r["total"]+r["margin"])/2),
        "away_score":int((r["total"]-r["margin"])/2)} for r in a_rows if r["season"]==last]
    coverage=[r for r in a_rows if r["season"]==last and r["id"] in with_epa]
    info=dict(asof_utc=at.isoformat(),model=MODEL,season=last,week=next_week,
              games=slates,history=history,validation=v,sources=[SCHEDULE,
                    "https://github.com/nflverse/nflverse-data/releases/tag/pbp"],
              coverage=dict(pbp_games_by_season=pbp_games,games_training_production=len(past),
                            completed_games_with_epa=len(coverage),
                            latest_epa_game=max((r["kickoff_utc"] for r in coverage),default=None),
                            completed_games_missing_epa=sum(r["season"]==last for r in a_rows)-len(coverage)),
              source_sha256=fingerprints,
              limitations=["No injury, quarterback-replacement or weather adjustment is fitted in v1.",
                           "Latest finished team inputs are prior calendar day in Eastern Time; no same-day updates.",
                           "Future weeks reuse today’s team ratings; they are provisional, not locked forecasts.",
                           "No odds in features. Sharp lines are an evaluation-only input.",
                           "Model intervals are Gaussian estimates. The ridge model scenario bootstraps the model’s paired historical errors and can overproduce exact ties; its outcomes are not a separate calibrated model."])
    if injury_coverage is not None:
        info["injury_coverage"]=injury_coverage
        info["limitations"][0]=("Injury overlay adjusts moneyline and spread only, when both official reports are available and at least one confirmed absence maps to prior snaps. It does not adjust totals. A separate outdoor wind-only totals forecast may apply. Frozen Ridge results remain nested under injury.baseline.")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(info,allow_nan=False,separators=(",",":"))+"\n")
    if a.replay:
        a.replay.write_text(json.dumps({"games":hold},allow_nan=False,separators=(",",":"))+"\n")
    print(json.dumps(dict(validation=v,coverage=info["coverage"],season=last,week=next_week,games=len(slates)),indent=2))
if __name__=="__main__":main()
