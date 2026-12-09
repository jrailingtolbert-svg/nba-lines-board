"""Pregame confirmed availability overlay, separate from frozen EPA Ridge v1."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
import json, re, unicodedata

import numpy as np
import pandas as pd
from scipy.special import ndtr

BASE_FIELDS=('projected_margin','projected_total','projected_home','projected_away',
             'p_home','p_away','p_tie','margin_sd','total_sd','margin_p10','margin_p90','total_p10','total_p90')
GROUPS=['QB','SKILL','OL','FRONT','BACK']
ROLE={
 'QB':{'QB'},'SKILL':{'RB','FB','HB','WR','TE'},'OL':{'OL','OT','OG','G','T','C'},
 'FRONT':{'DL','DE','DT','NT','LB','ILB','OLB','EDGE'},'BACK':{'S','FS','SS','DB','CB'}
}
BASE='https://github.com/nflverse/nflverse-data/releases/download/'
HARD={'out','inactive','ir','injured reserve'}
VALID=HARD|{'questionable','doubtful','dnp','limited','full','probable','active','cleared'}
GSIS=re.compile(r'00-\d{7}\Z')
OFFICIAL=set('azcardinals.com atlantafalcons.com baltimoreravens.com buffalobills.com panthers.com chicagobears.com bengals.com clevelandbrowns.com dallascowboys.com denverbroncos.com detroitlions.com packers.com houstontexans.com colts.com jaguars.com chiefs.com therams.com chargers.com raiders.com miamidolphins.com vikings.com patriots.com neworleanssaints.com giants.com newyorkjets.com philadelphiaeagles.com steelers.com seahawks.com 49ers.com buccaneers.com tennesseetitans.com commanders.com nfl.com'.split())

def group(position):
    return next((g for g, values in ROLE.items() if str(position).upper() in values),None)

def key(name):
    return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(name)).casefold())

def clock(s):
    if not isinstance(s,str):
        raise ValueError('timestamp must be a string with timezone')
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None:
        raise ValueError('timestamp requires an explicit offset')
    return pd.Timestamp(d).tz_convert('UTC')

def source_ok(s):
    if not isinstance(s,str):return False
    u=urlparse(s)
    return (u.scheme=='https' and u.hostname and u.hostname.removeprefix('www.') in OFFICIAL
            and not u.username and not u.password)

def parse_reports(game, doc, asof):
    """Manifest reports are explicit attestations linking to official evidence, not scraped assumptions."""
    out={}
    reports=doc.get('games',{}).get(game['id'],{}).get('reports',[])
    for row in reports:
        try:
            team=row['team']; when=clock(row['known_at_utc']); url=row['source']
            if team not in (game['home'],game['away']) or not source_ok(url):
                continue
            if when>asof or when>=clock(game['kickoff_utc']):
                continue
            statuses=row['statuses']
            if not isinstance(statuses,list):
                continue
            # A report dated for another week cannot establish coverage for this event.
            if when<clock(game['kickoff_utc'])-pd.Timedelta(days=10):
                continue
            out.setdefault(team,[]).append((when,url,statuses))
        except (KeyError,ValueError,TypeError,AttributeError):
            continue
    return out

def load_snap_data(cache, season, schedule, asof, refresh, fetch, canon):
    """Current and up to two preceding regular seasons; only completed days as of refresh."""
    by_team={}; identity={}
    tip_by_id=schedule.set_index('game_id')
    local_day=asof.tz_convert('America/New_York').date()
    for y in range(season-2,season+1):
        roster=cache/f'injury_roster_{y}.csv'; snap=cache/f'injury_snap_{y}.csv'
        for p,url in ((roster,f'weekly_rosters/roster_weekly_{y}.csv'),(snap,f'snap_counts/snap_counts_{y}.csv')):
            if refresh and (y==season or not p.exists()):
                fetch(BASE+url,p)
        r=pd.read_csv(roster,usecols=['gsis_id','pfr_id','position','team','full_name'],dtype=str).dropna(subset=['gsis_id'])
        m=r.dropna(subset=['pfr_id'])
        ids={k:g.gsis_id.iloc[0] for k,g in m.groupby('pfr_id') if g.gsis_id.nunique()==1}
        positions={k:group(g.position.mode()[0]) for k,g in r.dropna(subset=['position']).groupby('gsis_id')}
        r['role_key']=[(canon(t),key(n),group(p)) for t,n,p in zip(r.team,r.full_name,r.position)]
        fallback={k:g.gsis_id.iloc[0] for k,g in r.groupby('role_key') if g.gsis_id.nunique()==1}
        if y==season:
            r=r[r.team.notna() & r.full_name.notna()].copy()
            r['identity']=[(canon(t),key(n)) for t,n in zip(r.team,r.full_name)]
            identity={k:(g.gsis_id.iloc[0],positions[g.gsis_id.iloc[0]]) for k,g in r.groupby('identity')
                      if g.gsis_id.nunique()==1 and g.gsis_id.iloc[0] in positions}
        p=pd.read_csv(snap,usecols=['game_id','game_type','pfr_player_id','position','player','team','offense_pct','defense_pct'])
        p=p[p.game_type.eq('REG')].copy()
        p.team=p.team.map(canon)
        p['pid']=[ids.get(i) or fallback.get((t,key(n),group(g))) for i,t,n,g in zip(p.pfr_player_id,p.team,p.player,p.position)]
        p['g']=[positions.get(pid) or group(pos) for pid,pos in zip(p.pid,p.position)]
        p['share']=np.where(p.g.isin(['QB','SKILL','OL']),p.offense_pct,p.defense_pct)
        for (gid,team),rows in p.groupby(['game_id','team']):
            if gid not in tip_by_id.index:continue
            meta=tip_by_id.loc[gid]
            if pd.isna(meta.home_score) or pd.isna(meta.away_score) or pd.isna(meta.kickoff):
                continue
            day=meta.kickoff.tz_convert('America/New_York').date()
            if day>=local_day:continue
            ii=rows.dropna(subset=['pid','g','share']).drop_duplicates('pid')
            values={x.pid:(x.g,float(x.share)) for x in ii.itertuples() if 0<=x.share<=1}
            if values:by_team.setdefault(team,[]).append((day,y,values))
    return {t:sorted(rows,key=lambda x:x[0])[-32:] for t,rows in by_team.items()},identity

def exposures(mem, age, gsis):
    if not gsis or not mem:return None,None,None
    # Same decay, cross-season discount, prior, and role shares as the replay.
    weights=np.array([.5**(i/5)*(.5 if y<age else 1) for i,(_,y,_) in enumerate(mem[::-1])])
    samples=[roles.get(gsis,(None,0.)) for _,_,roles in mem[::-1]]
    share=np.array([p for _,p in samples]); selected=share>.025
    role=next((r for r,p in samples if r is not None),None)
    if role is None or not selected.any():return role,None,None
    healthy=float(sum(weights[selected]*share[selected])/sum(weights[selected]))
    remaining=float(sum(weights*share)/(sum(weights)+2.5))
    return role,healthy,remaining

def injury_rows(reports, mem, identity, season):
    results={}
    for team, updates in reports.items():
        chosen={}
        for when,url,rows in sorted(updates,key=lambda q:q[0]):
            for r in rows:
                try:
                    name=str(r['player']).strip(); status=r['status'].strip().lower()
                    if status not in VALID or not key(name):continue
                    mapped,role=identity.get((team,key(name)),(None,None))
                    explicit=r.get('gsis_id')
                    if explicit and (not isinstance(explicit,str) or not GSIS.fullmatch(explicit) or explicit!=mapped):continue
                    if explicit and not mapped:continue
                    prev=chosen.get(mapped or key(name))
                    if prev and prev['known_at_utc']==when.isoformat() and prev['status']!=status:
                        status='conflicting'
                    observed_role,healthy,remaining=exposures(mem.get(team,[]),season,mapped)
                    chosen[mapped or key(name)]=dict(player=name,gsis_id=mapped,team=team,role=role or observed_role,
                        status=status,confirmed_out=status in HARD,known_at_utc=when.isoformat(),source=url,
                        healthy_snap_share=healthy,remaining_snap_share=remaining)
                except (KeyError,ValueError,TypeError,AttributeError):
                    continue
        results[team]=list(chosen.values())
    return results

def overlay(game,reports, mem,identity,fit):
    base={k:game[k] for k in BASE_FIELDS}
    data=dict(status='missing_verified_team_report',baseline=base, reports={
        t:[dict(known_at_utc=when.isoformat(),source=url) for when,url,_ in records] for t,records in reports.items()},
        delta_margin=0.,delta_total=0.,method=fit['id'])
    game['injury']=data
    by_team=injury_rows(reports,mem,identity,game['season'])
    data['players']=[r for p in by_team.values() for r in p]
    h,a=game['home'],game['away']
    if not all(t in reports for t in (h,a)):return
    if not all(mem.get(t) for t in (h,a)):
        data['status']='snap_history_unavailable';return
    if any(r['status']=='conflicting' for r in data['players']):
        data['status']='conflicting_verified_status';return
    out=[r for r in data['players'] if r['confirmed_out']]
    if not out:
        data['status']='no_confirmed_out';return
    mapped=[r for r in out if r['role'] in GROUPS and r['remaining_snap_share'] is not None]
    if not mapped:
        data['status']='no_mapped_confirmed_out';return
    shares={(t,g):sum(r['remaining_snap_share'] for r in mapped if r['team']==t and r['role']==g)
            for t in (h,a) for g in GROUPS}
    x=[value for g in GROUPS for value in (shares[a,g]-shares[h,g],shares[a,g]+shares[h,g])]
    dm,dt=np.clip(np.asarray(fit['coefficients'])@x,-fit['clip'],fit['clip'])
    m=base['projected_margin']+float(dm); t=base['projected_total']+float(dt)
    ph=float(ndtr(m/base['margin_sd']))*(1-base['p_tie'])
    game.update(projected_margin=m,projected_total=t,projected_home=(m+t)/2,projected_away=(t-m)/2,
                p_home=ph,p_away=1-ph-base['p_tie'],
                margin_p10=base['margin_p10']+float(dm),margin_p90=base['margin_p90']+float(dm),
                total_p10=base['total_p10']+float(dt),total_p90=base['total_p90']+float(dt))
    data.update(status='applied',mapped_confirmed_out=len(mapped),unmapped_confirmed_out=len(out)-len(mapped),
                delta_margin=float(dm),delta_total=float(dt))

def apply_slate(games,schedule,asof,week,cache,fetch_live,manifest,fetch,canon):
    fit=json.loads(Path(__file__).with_name('injury_remaining_fit.json').read_text())
    assert fit['groups']==GROUPS and fit['targets']==['margin','total']
    try:
        doc=json.loads(manifest.read_text())
        if not isinstance(doc.get('games'),dict):raise ValueError('invalid injury schema')
    except (AttributeError,OSError,ValueError,TypeError):
        doc={}
    by_game={}
    for g in games:
        if g['week']!=week:continue
        try:by_game[g['id']]=parse_reports(g,doc,asof)
        except (AttributeError,TypeError):by_game[g['id']]={}
    partial={}
    error=None
    if any(by_game.values()) and games:
        try:
            mem,ids=load_snap_data(cache,games[0]['season'],schedule,asof,fetch_live,fetch,canon)
        except (OSError,ValueError,KeyError,RuntimeError) as exc:
            mem,ids={},{}
            error=type(exc).__name__
    else:
        mem,ids={},{}
    for g in games:
        if g['week']!=week:continue
        overlay(g,by_game.get(g['id'],{}),mem,ids,fit)
        status=g['injury']['status']
        partial[status]=partial.get(status,0)+1
    return dict(method=fit['id'],active_week=week,states=partial,snap_source_error=error)
