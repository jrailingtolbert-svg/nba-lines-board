"""Build browsable NFL player supplements from the same public NFLverse extracts as PULSE."""
from pathlib import Path
from collections import defaultdict
import argparse,csv,base64,gzip,json,math,re
from urllib.request import urlretrieve

ROOT=Path(__file__).resolve().parents[2]
PID=re.compile(r'00-\d{7}$')
TEAMS=set('ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LA LAC LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS'.split())
ALIASES={'LAR':'LA','JAC':'JAX','WSH':'WAS','WFT':'WAS'}
STATS='def_tackles_solo def_tackle_assists def_tackles_for_loss def_sacks def_qb_hits def_interceptions def_pass_defended def_fumbles_forced fg_made fg_att pat_made pat_att pt_att pt_yards kickoff_return_yards'.split()
DEF=set('CB DB DE DL DT EDGE FS ILB LB NT OLB S SS'.split())
SKILL=set('QB RB FB WR TE'.split())
def canon(t):return ALIASES.get(t,t)
def rows(path):
    with path.open(newline='') as f:yield from csv.DictReader(f)
def number(v):
    try:x=float(v)
    except (TypeError,ValueError):return None
    return (int(x) if x.is_integer() else x) if math.isfinite(x) else None
def photo(v):
    a=re.fullmatch(r'https://static\.www\.nfl\.com/image/upload/[^/]+/league/([A-Za-z0-9_-]+)',v or '')
    return a[1] if a else None
def pack(path,d):
    path.write_text(base64.b64encode(gzip.compress(json.dumps(d,separators=(',',':'),ensure_ascii=False).encode(),mtime=0)).decode()+'\n')
def build(rosters,stats,history):
    games={q['id']:q for q in history['game_history']}
    active={};metadata={}
    st={}
    for p in stats:
        for r in rows(p):
            pid=r['player_id'];t=canon(r['team']);evt=r['game_id'];g=games.get(evt)
            if not (PID.fullmatch(pid) and g and g['type']=='REG' and g['status']=='final' and t in {g['home'],g['away']}):continue
            yr=g['season'];pos=r['position'];nm=r['player_display_name'] or r['player_name']
            m=metadata.setdefault(pid,dict(name=nm,position=pos))
            if not m.get('portrait') and photo(r['headshot_url']):m['portrait']=photo(r['headshot_url'])
            v={k:n for k in STATS if (n:=number(r.get(k))) is not None}
            fields={k:n for k,n in v.items() if n!=0}
            if pos in DEF:
                fields.update({k:n for k,n in v.items() if k.startswith('def_')})
            if pos=='K':fields.update({k:n for k,n in v.items() if k.startswith(('fg_','pat_'))})
            if pos=='P':fields.update({k:n for k,n in v.items() if k.startswith('pt_')})
            if not fields:continue
            st[pid,evt]={'id':pid,'event_id':evt,'team':t,'season':yr,'week':g['week'],'position':pos,**fields}
    for p in rosters:
        buf=[r for r in rows(p) if r['game_type']=='REG' and r['week'].isdigit() and PID.fullmatch(r['gsis_id']) and canon(r['team']) in TEAMS]
        if not buf:continue
        y=int(buf[0]['season']);latest={t:max(int(r['week']) for r in buf if canon(r['team'])==t) for t in {canon(r['team']) for r in buf}}
        for r in sorted(buf,key=lambda r:int(r['week'])):
            pid=r['gsis_id'];t=canon(r['team']);row_week=int(r['week']);pos=r['position'];name=r['full_name']
            if row_week==latest[t] and r.get('status') in {'ACT','RES','INA','PUP','NON','DEV','SUS','EXE'}:
                active.setdefault(y,{}).setdefault(t,{})[pid]=[pos,r['status'],r.get('jersey_number') or None]
            m=metadata.setdefault(pid,dict(name=name,position=pos))
            if r.get('espn_id','').isdigit():m['espn']=r['espn_id']
            if photo(r.get('headshot_url')):m['portrait']=photo(r['headshot_url'])
        for ts in active.get(y,{}).values():
            assert all(id in metadata for id in ts)
    return {'version':1,'sources':{'rosters':'https://github.com/nflverse/nflverse-data/releases/tag/weekly_rosters','headshots':'https://static.www.nfl.com/'},'rosters':active,'players':metadata}, {'version':1,'sources':{'stats':'https://github.com/nflverse/nflverse-data/releases/tag/stats_player'},'rows':list(st.values())}
def refresh_rosters(cache,season):
    files=[]
    cache.mkdir(parents=True,exist_ok=True)
    for y in (season-1,season):
        path=cache/f'injury_roster_{y}.csv'
        if y==season or not path.exists():
            tmp=path.with_suffix('.part')
            try:
                urlretrieve(f'https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_{y}.csv',tmp)
                with tmp.open(newline='') as f:
                    header=next(csv.reader(f),[])
                if not {'gsis_id','week','game_type','season','team','status'}.issubset(header):
                    raise ValueError('Unexpected weekly roster source schema')
                tmp.replace(path)
            finally:tmp.unlink(missing_ok=True)
        files.append(path)
    return files

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--roster',nargs='+',type=Path)
    p.add_argument('--stats',nargs='+',type=Path,default=[ROOT/'history'/f'players{x}.csv' for x in (2025,2026)])
    p.add_argument('--history',type=Path,default=ROOT/'history/data.json')
    p.add_argument('--out',type=Path,default=Path('.'))
    p.add_argument('--fetch-rosters',type=Path,help='Cache directory for live weekly rosters; requires --season.')
    p.add_argument('--season',type=int)
    a=p.parse_args()
    if a.fetch_rosters and (not a.season or a.roster):p.error('--fetch-rosters requires --season and replaces --roster')
    roster=a.roster or (refresh_rosters(a.fetch_rosters,a.season) if a.fetch_rosters else
                       [ROOT/'model/cache'/f'injury_roster_{x}.csv' for x in (2025,2026)])
    r,s=build(roster,a.stats,json.loads(a.history.read_text()))
    for y,clubs in r['rosters'].items():
        if set(clubs)!=TEAMS:raise ValueError(f'{y} roster snapshot missing teams: {sorted(TEAMS-set(clubs))}')
    if len(r['rosters'])!=2 or not s['rows']:raise ValueError('Incomplete archive')
    a.out.mkdir(parents=True,exist_ok=True)
    pack(a.out/'nfl-rosters.json.gz.b64',r);pack(a.out/'nfl-profile-stats.json.gz.b64',s)
    print('players',len(r['players']), 'rosters',[(y,len(z),sum(map(len,z.values()))) for y,z in r['rosters'].items()], 'game rows',len(s['rows']))
