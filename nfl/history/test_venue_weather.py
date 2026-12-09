import unittest
from venue_weather import match_event,record,parse_report,ts
ASOF=ts('2026-12-09T15:49:00Z')
class TestVenue(unittest.TestCase):
    def setUp(self):
        self.r=dict(game_id='2026_14_MIN_NE',espn='401873109',stadium_id='BOS00',stadium='Gillette Stadium',gameday='2026-12-10',gametime='20:15',home_team='NE',away_team='MIN',location='Home',home_score='',away_score='',temp='',wind='',roof='outdoors')
        self.es={'header':{'competitions':[{'id':'401873109','date':'2026-12-11T01:15Z','competitors':[{'homeAway':'home','team':{'abbreviation':'NE'}},{'homeAway':'away','team':{'abbreviation':'MIN'}}]}]},'gameInfo':{'weather':{'temperature':38,'gust':6,'precipitation':7},'venue':{'address':{'city':'Foxborough','state':'MA','country':'USA'}}}}
    def test_exact_match_and_gust(self):
        e=match_event(self.r,self.es)
        x=record(self.r,ASOF,e)
        self.assertEqual((x['stadium'],x['city'],x['roof_status']),('Gillette Stadium','Foxborough','outdoors'))
        self.assertEqual(x['kickoff_utc'],'2026-12-11T01:15:00Z')
        self.assertEqual(x['weather']['wind_gust_mph'],6)
        self.assertIsNone(x['weather']['wind_speed_mph'])
        self.assertEqual(x['weather']['kind'],'kickoff_forecast')
        self.assertIsNone(x['weather']['issued_at_utc'])
    def test_refuse_wrong_team_or_kickoff(self):
        self.assertFalse(match_event(dict(self.r,home_team='BUF'),self.es))
        self.assertFalse(match_event(dict(self.r,gametime='20:17'),self.es))
        self.assertFalse(match_event(dict(self.r,espn='9999'),self.es))
    def test_indoor_and_retractable(self):
        e=match_event(self.r,self.es)
        a=record(dict(self.r,stadium_id='DET00',roof='dome'),ASOF,e)
        self.assertEqual(a['weather']['kind'],'indoors')
        self.assertIsNone(a['weather']['temperature_f'])
        b=record(dict(self.r,stadium_id='DAL00',roof='closed'),ASOF,e)
        self.assertEqual((b['roof_type'],b['roof_status']),('retractable','unknown'))
    def test_reported_not_forecast_and_stale(self):
        e=match_event(self.r,self.es)
        x=record(dict(self.r,home_score='24',away_score='21'),ASOF,e,archive='Sunny Temp: 57° F, Humidity: 55%, Wind: NW 4 mph')
        self.assertEqual((x['weather']['kind'],x['weather']['temperature_f'],x['weather']['wind_speed_mph']),('reported_game_conditions',57,4))
        v=record(self.r,ASOF,e)
        self.assertEqual(record(self.r,ts('2026-12-09T16:00Z'),prior=v)['weather']['kind'],'kickoff_forecast')
        self.assertEqual(record(self.r,ts('2026-12-10T00:00Z'),prior=v)['weather']['kind'],'unavailable')
    def test_forecast_not_actual_when_past(self):
        a=record(self.r,ASOF,match_event(self.r,self.es))
        x=record(self.r,ts('2026-12-11T01:16Z'),prior=a)
        self.assertEqual(x['weather']['kind'],'unavailable')
    def test_report_regex_and_neutral(self):
        self.assertEqual(parse_report('Temp: 6° F, Humidity: 38%, Wind: N 13 mph')['wind_speed_mph'],13)
        a=record(dict(self.r,location='Neutral',stadium='Tottenham Hotspur Stadium',stadium_id='JAX00'),ASOF)
        self.assertEqual((a['city'],a['country'],a['neutral_site']),('London','United Kingdom',True))
