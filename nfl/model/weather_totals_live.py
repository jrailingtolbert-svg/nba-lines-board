"""EPA Ridge weather overlay: only sustained kickoff wind on fixed exposed U.S. venues.

No wager selector, spread/win change, or Snap/data display change is performed here.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC,datetime,timedelta
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo
import argparse,csv,json,math,re

P=Path(__file__).resolve().parent
POLICY='epa-2026-outdoor-total-wind-2024-25-v1'
SOURCE='nws_hourly_point_wind'
LEAD_LIMIT=timedelta(hours=48)
ISSUE_AGE=timedelta(hours=24)
FETCH_AGE=timedelta(hours=6)
ET=ZoneInfo('America/New_York')
UA='PULSE NFL (public data research; https://jrailingtolbert-svg.github.io/nba-lines-board/nfl/)'
TEAM_ALIASES={'OAK':'LV','SD':'LAC','STL':'LA','LAR':'LA','JAC':'JAX','WSH':'WAS','WFT':'WAS'}
FIELDS=('projected_home','projected_away','projected_total','total_p10','total_p90')

def clock(v):
    if not isinstance(v,str):return None
    try:t=datetime.fromisoformat(v.replace('Z','+00:00'))
    except ValueError:return None
    return t.astimezone(UTC) if t.tzinfo is not None else None

def normal(v):return re.sub(r'[^a-z0-9]','',str(v).lower())

def nws_url(url,kind):
    try:u=urlparse(url)
    except (ValueError,AttributeError,TypeError):return False
    if u.scheme!='https' or u.netloc!='api.weather.gov' or u.params or u.query or u.fragment:
        return False
    regex={'points':r'/points/-?\d+\.\d+,-?\d+\.\d+', 'hourly':r'/gridpoints/[A-Z]{3}/\d+,\d+/forecast/hourly'}
    return bool(re.fullmatch(regex[kind],u.path))

def get_json(url,kind):
    if not nws_url(url,kind):raise ValueError('unexpected NOAA/NWS endpoint')
    h=Request(url,headers={'Accept':'application/geo+json','User-Agent':UA})
    with urlopen(h,timeout=10) as r:
        if not nws_url(r.geturl(),kind):raise ValueError('unexpected NOAA/NWS redirect')
        return json.load(r)

def stadium_match(meta,reg):
    if not isinstance(meta,dict) or meta.get('roof','').lower()!='outdoors':return None
    a=reg.get(meta.get('stadium_id'))
    if not a:return None
    # Both ID and mapped current name are required to catch neutral games mislabeled as home.
    if normal(meta.get('stadium')) not in a['aliases']:return None
    return a

def schedule(path):
    d={}
    with open(path,newline='') as f:
        for r in csv.DictReader(f):
            if r.get('game_type')!='REG':continue
            d[r['game_id']]=r
    return d

def matches(game,row):
    try:
        tip=datetime.fromisoformat(row['gameday']+'T'+row['gametime']).replace(tzinfo=ET).astimezone(UTC)
        return (tip==clock(game['kickoff_utc']) and int(row['season'])==int(game['season'])
            and int(row['week'])==int(game['week'])
            and all(TEAM_ALIASES.get(row[f'{side}_team'],row[f'{side}_team'])==game[side] for side in ('home','away'))
            and str(row['away_score']).strip()=='' and str(row['home_score']).strip()=='')
    except (ValueError,TypeError,KeyError):return False

def extract(artifact,k,observed,nws_point,nws_hourly,game_id,venue_id):
    """Capture only the exact valid period's explicit sustained mph (no ranges, no gust)."""
    if not nws_url(nws_point,'points') or not nws_url(nws_hourly,'hourly'):return None
    p=artifact.get('properties',{})
    issued=clock(p.get('updateTime') or p.get('updated'));generated=clock(p.get('generatedAt'))
    if not issued or not generated or not issued<=generated<=observed<k:return None
    if observed-issued>ISSUE_AGE or k-issued>LEAD_LIMIT:return None
    ps=[]
    for v in p.get('periods',[]):
        a,b=clock(v.get('startTime')),clock(v.get('endTime'))
        if a and b and a<=k<b and b-a==timedelta(hours=1):ps.append((a,b,v))
    if len(ps)!=1:return None
    a,b,z=ps[0]
    val=z.get('windSpeed')
    hit=re.fullmatch(r'(\d+(?:\.\d+)?) mph',val.strip()) if isinstance(val,str) else None
    if not hit or not 0<=float(hit[1])<=60:return None
    # Optional same-hour temperature for independent consumers; never read it for Ridge.
    value=z.get('temperature'); unit=z.get('temperatureUnit')
    temp=None
    if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value):
        normalized=value if unit=='F' else value*9/5+32 if unit=='C' else None
        if normalized is not None and -75<=normalized<=150:temp=float(normalized)
    return dict(kind='kickoff_forecast',metric='sustained_wind_mph',provider=SOURCE,
                temperature_f=temp,venue_exposure='fixed_outdoor',
                event_id=game_id,stadium_id=venue_id,kickoff_utc=k.isoformat(),wind_speed_mph=float(hit[1]),
                valid_from_utc=a.isoformat(),valid_until_utc=b.isoformat(),issued_at_utc=issued.isoformat(),
                generated_at_utc=generated.isoformat(),observed_at_utc=observed.isoformat(),source=nws_hourly,point_source=nws_point)

def collect_game(game,row,reg,fetch=get_json):
    k=clock(game.get('kickoff_utc'));now=datetime.now(UTC)
    if not k or not now<k or k-now>LEAD_LIMIT or not matches(game,row):return None
    a=stadium_match(row,reg)
    if not a:return None
    try:
        point=f'https://api.weather.gov/points/{a["lat"]:.4f},{a["lon"]:.4f}'
        hourly=fetch(point,'points').get('properties',{}).get('forecastHourly')
        if not nws_url(hourly,'hourly'):return None
        doc=fetch(hourly,'hourly')
        obs=datetime.now(UTC)
        return extract(doc,k,obs,point,hourly,game['id'],row['stadium_id'])
    except (OSError,ValueError,TypeError,AttributeError,KeyError):
        return None

def validate(r,game,venue,asof,reg):
    if not isinstance(r,dict):return False
    k=clock(game.get('kickoff_utc'))
    vals=[clock(r.get(f)) for f in ('issued_at_utc','generated_at_utc','observed_at_utc','valid_from_utc','valid_until_utc')]
    if not k or any(v is None for v in vals):return False
    issue,generated,obs,a,b=vals
    n=r.get('wind_speed_mph')
    met=reg[venue]
    point=f'https://api.weather.gov/points/{met["lat"]:.4f},{met["lon"]:.4f}'
    return (r.get('kind')=='kickoff_forecast' and r.get('provider')==SOURCE and r.get('metric')=='sustained_wind_mph'
        and r.get('event_id')==game['id'] and r.get('stadium_id')==venue and clock(r.get('kickoff_utc'))==k
        and r.get('point_source')==point and nws_url(r.get('source'),'hourly') and a<=k<b and b-a==timedelta(hours=1)
        and issue<=generated<=obs<=asof<k and asof-obs<=FETCH_AGE and asof-issue<=ISSUE_AGE and k-issue<=LEAD_LIMIT
        and isinstance(n,(int,float)) and not isinstance(n,bool) and math.isfinite(n) and 0<=n<=60)

def apply(doc, games_schedule, manifest, asof,reg,fit):
    """Apply after the unchanged-model forecast computation so its scenarios remain as frozen."""
    assert fit['version']==POLICY
    counts={}
    for g in doc.get('games',[]):
        if g.get('season')!=doc.get('season') or g.get('week')!=doc.get('week'):
            continue
        # Seasonal fixed calibration: never carry this coefficient into a later season.
        if g.get('season')!=int(fit['fitted_through_season'])+1:continue
        r=games_schedule.get(g['id']);k=clock(g.get('kickoff_utc'))
        if not k or k<=asof or not matches(g,r):continue
        # Use the first explicitly saved pre-weather numbers if an already-decorated object is supplied.
        base=(g.get('weather_totals') or {}).get('baseline') or {key:g[key] for key in FIELDS}
        for key in FIELDS:g[key]=base[key]
        meta=dict(status='not_eligible_venue',method=POLICY,delta_total_points=0.,baseline=base,
                  applied_at_utc=asof.isoformat())
        g['weather_totals']=meta
        if stadium_match(r,reg):
            f=manifest.get('games',{}).get(g['id'])
            meta['status']='sustained_wind_forecast_unavailable'
            if validate(f,g,r['stadium_id'],asof,reg):
                wind_term=min(fit['wind_cap_mph'],f['wind_speed_mph'])-fit['wind_center_mph']
                d=fit['exposed_total_offset_points']+fit['total_slope_per_mph']*wind_term
                d=max(-fit['tested_clip_points'],min(fit['tested_clip_points'],d))
                for key in FIELDS:g[key]=base[key]+(d/2 if key.startswith('projected_') and key!='projected_total' else d)
                meta.update(status='applied',delta_total_points=d,forecast=f)
        counts[meta['status']]=counts.get(meta['status'],0)+1
    doc['weather_totals_coverage']={'method':POLICY,'only':'fixed-outdoor game totals','counts':counts,
         'asof_utc':asof.isoformat(),'validation_scope':'ECMWF archive fit; NWS hourly point wind deployment, no exact-price edge established'}
    return doc

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',type=Path,required=True);p.add_argument('--schedule',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--fetch',action='store_true');mode.add_argument('--manifest',type=Path)
    p.add_argument('--save-manifest',type=Path);p.add_argument('--asof')
    a=p.parse_args()
    if a.fetch and a.asof:p.error('cannot backdate a fresh NWS fetch')
    if a.asof and clock(a.asof) is None:p.error('asof requires explicit UTC offset')
    reg=json.loads((P/'weather_venues.json').read_text());fit=json.loads((P/'weather_totals_fit.json').read_text())
    doc=json.loads(a.model.read_text());s=schedule(a.schedule)
    if a.fetch:
        upcoming=[g for g in doc['games'] if g['season']==doc['season'] and g['week']==doc['week']]
        with ThreadPoolExecutor(max_workers=4) as pool:
            f=list(pool.map(lambda g:collect_game(g,s.get(g['id']),reg),upcoming))
        m={'games':{r['event_id']:r for r in f if r},'provider':SOURCE}
    else:
        try:m=json.loads(a.manifest.read_text())
        except (OSError,ValueError):m={}
        if not isinstance(m,dict) or not isinstance(m.get('games'),dict):m={}
    asof=clock(a.asof) if a.asof else datetime.now(UTC)
    if a.save_manifest:a.save_manifest.write_text(json.dumps(m,allow_nan=False,indent=2)+'\n')
    a.out.write_text(json.dumps(apply(doc,s,m,asof,reg,fit),allow_nan=False,separators=(',',':'))+'\n')
    print(json.dumps(doc['weather_totals_coverage'],indent=2))
if __name__=='__main__':main()
