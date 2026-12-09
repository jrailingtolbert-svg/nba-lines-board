import json
from datetime import datetime,timezone
from pathlib import Path
from copy import deepcopy
import snap_weather_totals as S
G={'id':'2026_14_MIN_NE','season':2026,'week':14,'kickoff_utc':'2026-12-11T01:15:00Z'}
NOW=datetime(2026,12,9,16,tzinfo=timezone.utc)
g={G['id']:dict(game_type='REG',roof='outdoors',stadium='Gillette Stadium',stadium_id='BOS00',season='2026',week='14',gameday='2026-12-10',gametime='20:15')}
r={'BOS00':dict(lat=42.0909,lon=-71.2643,aliases=['gillettestadium'])}
f=dict(kind='kickoff_forecast',metric='sustained_wind_mph',provider='nws_hourly_point_wind',event_id=G['id'],venue_exposure='fixed_outdoor',
       stadium_id='BOS00',kickoff_utc=G['kickoff_utc'],wind_speed_mph=13.,temperature_f=29.,valid_from_utc='2026-12-11T01:00:00Z',valid_until_utc='2026-12-11T02:00:00Z',
       issued_at_utc='2026-12-09T15:11:04Z',generated_at_utc='2026-12-09T15:31:27Z',observed_at_utc='2026-12-09T15:55:27Z',
       source='https://api.weather.gov/gridpoints/BOX/67,88/forecast/hourly',point_source='https://api.weather.gov/points/42.0909,-71.2643')
fit=json.loads((Path(__file__).parent/'snap_weather_fit.json').read_text())
def cfg(f=f,g=g):return (g,r,{G['id']:f},fit)
assert S.parse(G,cfg(),NOW)[0]
for bad in ({'temperature_f':None},{'wind_speed_mph':'5 to 10 mph'},{'point_source':'https://attacker.com/points/42.0909,-71.2643'},
            {'venue_exposure':'retractable'},{'observed_at_utc':'2026-12-09T16:01:00Z'},{'kind':'observed_state'},{'issued_at_utc':'2026-12-08T12:00:00Z'}):
    assert S.parse(G,cfg({**f,**bad}),NOW)[0] is None,bad
assert S.parse(G,cfg(g={G['id']:{**g[G['id']],'roof':'closed'}}),NOW)[0] is None
base={'projected_total':46.,'projected_margin':4.,'p_home':.61,'players':[{'player':'A'}],'ranges':{'total':[30.,46.,60.]}}
frozen=deepcopy(base)
def game(*args):return dict(projected_total=44.5,ranges={'total':[27.,45.,62.]},p_home=.01,projected_margin=-7.,players=['WR2 not copied'])
S.display(base,game,{},G,[],20,1,{},NOW,cfg())
assert {k:v for k,v in base.items() if k!='weather_total_projection'}==frozen
assert base['weather_total_projection']['projected_total']==44.5
print('Verified weather-only display, sealed non-total forecasts, timestamps, source/venue match and missing inputs.')
