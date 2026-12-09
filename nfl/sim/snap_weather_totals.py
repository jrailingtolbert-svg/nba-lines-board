"""Opt-in NFL Snap weather total display only. No weather changes to base draws/props."""
import csv,json,math,re
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import numpy as np
UTC=timezone.utc
ET=ZoneInfo('America/New_York')
NAME='snap-fixed-outdoor-wind+cold-total-only-v1'
def dt(x):
    try:
        a=datetime.fromisoformat(str(x).replace('Z','+00:00'))
        return a.astimezone(UTC) if a.tzinfo else None
    except (TypeError,ValueError,OverflowError):return None
def valid_source(x,fmt):
    try:p=urlparse(str(x))
    except ValueError:return False
    shape=r'/points/-?\d+\.\d+,-?\d+\.\d+' if fmt=='point' else r'/gridpoints/[A-Z]{3}/\d+,\d+/forecast/hourly'
    return p.scheme=='https' and p.netloc=='api.weather.gov' and not (p.params or p.query or p.fragment) and bool(re.fullmatch(shape,p.path))
def value(x,limit):
    return isinstance(x,(float,int)) and not isinstance(x,bool) and math.isfinite(x) and limit[0]<=x<=limit[1]
def config(schedule,venues,manifest):
    if not venues or not manifest:return None
    try:
        v=json.loads(Path(venues).read_text());m=json.loads(Path(manifest).read_text());fit=json.loads((Path(__file__).parent/'snap_weather_fit.json').read_text())
        with Path(schedule).open(newline='') as f: games={z['game_id']:z for z in csv.DictReader(f)}
    except (OSError,ValueError,KeyError,TypeError):return None
    if not isinstance(v,dict) or not isinstance(m,dict) or not isinstance(m.get('games'),dict):return None
    return games,v,m['games'],fit
def parse(g,c,now):
    games,registry,manifest,fit=c
    row=games.get(g['id']); f=manifest.get(g['id']); k=dt(g.get('kickoff_utc'))
    if not row or not k or not now<k or k-now>timedelta(hours=48):return None,'not_pregame_48h'
    try:
        sch=datetime.fromisoformat(row['gameday']+'T'+row['gametime']).replace(tzinfo=ET).astimezone(UTC)
        if (row.get('game_type')!='REG' or int(row['season'])!=int(g['season']) or int(row['week'])!=int(g['week'])
              or sch!=k or row.get('home_score','').strip() or row.get('away_score','').strip()):return None,'not_unplayed_matched_schedule'
    except (TypeError,ValueError,KeyError):return None,'not_unplayed_matched_schedule'
    r=registry.get(row.get('stadium_id'))
    if not r or row.get('roof','').lower()!='outdoors' or re.sub(r'[^a-z0-9]','',str(row.get('stadium')).lower()) not in r.get('aliases',[]):
        return None,'no_fixed_open_air_stadium'
    if not isinstance(f,dict) or not f:return None,'no_verified_kickoff_forecast'
    if f.get('venue_exposure')!='fixed_outdoor' or f.get('kind')!='kickoff_forecast' or f.get('provider')!='nws_hourly_point_wind' or f.get('metric')!='sustained_wind_mph':
        return None,'not_nws_sustained_kickoff_forecast'
    station=f'https://api.weather.gov/points/{r["lat"]:.4f},{r["lon"]:.4f}'
    if (f.get('event_id')!=g['id'] or f.get('stadium_id')!=row['stadium_id'] or f.get('point_source')!=station or
          not valid_source(f['point_source'],'point') or not valid_source(f.get('source'),'hourly') or dt(f.get('kickoff_utc'))!=k):
        return None,'kickoff_geolocation_mismatch'
    i,gen,o,a,b=[dt(f.get(x)) for x in ('issued_at_utc','generated_at_utc','observed_at_utc','valid_from_utc','valid_until_utc')]
    if any(x is None for x in (i,gen,o,a,b)) or not i<=gen<=o<=now<k or not a<=k<b or b-a!=timedelta(hours=1):
        return None,'forecast_timing_invalid'
    if now-o>timedelta(hours=6) or now-i>timedelta(hours=24) or k-i>timedelta(hours=48):return None,'forecast_stale'
    wind=f.get('wind_speed_mph');temp=f.get('temperature_f')
    if not value(wind,(0.,60.)) or not value(temp,(-45.,130.)):return None,'missing_explicit_same_hour_temperature_or_wind'
    x=[np.clip((wind-8)/10,0,3),np.clip((45-temp)/20,0,3)]
    caps={'pass':.25,'catch':.35,'comp_gain':4.,'rush_gain':2.,'fg':.55}
    z={k:float(np.clip(z['wind']*x[0]+z['cold']*x[1],-caps[k],caps[k])) for k,z in fit.items()}
    return (z,f), 'verified'
def display(base,game,rates,g,history,draws,seed,proe,now,wx):
    if wx is None:return
    z,reason=parse(g,wx,now); rec={'status':reason,'method':NAME,'base_total':float(base['projected_total'])}
    if z is not None:
        controls,f=z
        if any(controls.values()):
            alternative=game(rates,{**g,'weather_delta_total_overlay':controls},history,draws,seed,proe)
            rec.update(status='verified_weather_total_only',projected_total=float(alternative['projected_total']),
              total_p10_p50_p90=[float(k) for k in alternative['ranges']['total']],
              delta_total_points=float(alternative['projected_total']-base['projected_total']),forecast=f)
        else:
            rec.update(status='verified_mild_neutral',projected_total=float(base['projected_total']),
              total_p10_p50_p90=list(base['ranges']['total']),delta_total_points=0.,forecast=f)
    # The base forecast, win/margin, existing player stats and paper output are intentionally not assigned here.
    base['weather_total_projection']=rec
