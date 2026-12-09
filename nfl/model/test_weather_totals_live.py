import copy,json,unittest
from datetime import UTC,datetime,timedelta
from pathlib import Path
from weather_totals_live import apply,extract,clock,validate,stadium_match

P=Path(__file__).resolve().parent
REG=json.loads((P/'weather_venues.json').read_text());FIT=json.loads((P/'weather_totals_fit.json').read_text())
GID='2026_14_MIN_NE'
K=clock('2026-12-11T01:15:00Z');NOW=clock('2026-12-09T16:00:00Z')
PT='https://api.weather.gov/points/42.0909,-71.2643'; HR='https://api.weather.gov/gridpoints/BOX/67,88/forecast/hourly'
S={GID:dict(gameday='2026-12-10',gametime='20:15',season='2026',week='14',stadium_id='BOS00',
             stadium='Gillette Stadium',roof='outdoors',home_team='NE',away_team='MIN',home_score='',away_score='')}
BASE={'season':2026,'week':14,'games':[dict(season=2026,week=14,id=GID,home='NE',away='MIN',kickoff_utc=K.isoformat(),
        projected_home=24.,projected_away=20.,projected_total=44.,total_p10=32.,total_p90=56.,
        projected_margin=4,p_home=.65,p_away=.346,p_tie=.004,margin_sd=11.2,
        model_scenarios={'total_p50':44,'p_home':.63,'margin_p50':4},
        injury={'status':'applied','baseline':{'projected_total':43.}})]}

def response(v='20 mph'):
    return {'properties':dict(updateTime='2026-12-09T15:00:00Z',generatedAt='2026-12-09T15:30:00Z',periods=[
        dict(startTime='2026-12-10T20:00:00-05:00',endTime='2026-12-10T21:00:00-05:00',windSpeed=v,windGust='35 mph')])}

class LiveWeather(unittest.TestCase):
    def test_extract_exact_period_and_sustained_only(self):
        r=extract(response(),K,NOW,PT,HR,GID,'BOS00')
        self.assertEqual(r['wind_speed_mph'],20.)
        for v in (None,'20 to 30 mph','35 mph gusts','15 km/h'):
            self.assertIsNone(extract(response(v),K,NOW,PT,HR,GID,'BOS00'))
        self.assertIsNone(extract(response(),K+timedelta(hours=1),NOW,PT,HR,GID,'BOS00'))
    def test_apply_total_only_even_with_injury_overlay_and_idempotent(self):
        r=extract(response(),K,NOW,PT,HR,GID,'BOS00')
        d=copy.deepcopy(BASE)
        g=apply(d,S,{'games':{GID:r}},NOW,REG,FIT)['games'][0];old=BASE['games'][0]
        self.assertEqual(g['weather_totals']['status'],'applied')
        self.assertNotEqual(g['projected_total'],old['projected_total'])
        self.assertAlmostEqual(g['projected_home']-g['projected_away'],old['projected_margin'])
        for k in ('projected_margin','margin_sd','p_home','p_away','p_tie','model_scenarios','injury'):
            self.assertEqual(g[k],old[k])
        self.assertAlmostEqual(g['projected_total'],g['projected_home']+g['projected_away'])
        first=g['projected_total']
        self.assertEqual(apply(d,S,{'games':{GID:r}},NOW,REG,FIT)['games'][0]['projected_total'],first)
    def test_reject_stale_untrusted_mismatched_and_posttip_manifest(self):
        r=extract(response(),K,NOW,PT,HR,GID,'BOS00')
        for v in ({'wind_speed_mph':None,'wind_gust_mph':33},{'source':'https://api.weather.gov.evil.net/a'},
                  {'event_id':'2026_14_OTHER'},{'observed_at_utc':'2026-12-09T16:00:01Z'},
                  {'issued_at_utc':'2026-12-08T10:00:00Z'},{'kickoff_utc':'2026-12-11T01:16:00Z'}):
            self.assertFalse(validate({**r,**v},BASE['games'][0],'BOS00',NOW,REG))
        self.assertFalse(validate(r,BASE['games'][0],'BOS00',K,REG))
    def test_logo_is_not_exposure_and_no_forecast_falls_back(self):
        self.assertIsNone(stadium_match({**S[GID],'stadium':'Tottenham Hotspur Stadium'},REG))
        self.assertIsNone(stadium_match({**S[GID],'roof':'closed'},REG))
        d=apply(copy.deepcopy(BASE),S,{},NOW,REG,FIT);g=d['games'][0]
        self.assertEqual(g['weather_totals']['status'],'sustained_wind_forecast_unavailable')
        self.assertEqual(g['projected_total'],44.)
    def test_after_kick_frozen_old_row_preserved(self):
        d=apply(copy.deepcopy(BASE),S,{},K,REG,FIT)
        self.assertEqual(d['games'][0],BASE['games'][0])
