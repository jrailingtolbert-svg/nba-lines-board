from datetime import datetime,timezone
import unittest
from build_history import relay_quotes,verified_props,team_data
g=dict(id='e1',home='NE',away='MIN',kickoff='2026-12-11T01:15:00Z',status='scheduled')
q=dict(home_team='New England Patriots',away_team='Minnesota Vikings',commence_time=g['kickoff'],bookmakers=[dict(key='circasports',last_update='2026-12-11T00:30:00Z',markets=[dict(key='spreads',outcomes=[dict(name='New England Patriots',price=-110,point=3),dict(name='Minnesota Vikings',price=-110,point=-3)])])])
def t(h):return datetime(2026,12,11,h,tzinfo=timezone.utc)
class TestHistory(unittest.TestCase):
 def test_expired_or_future_quotes(self):
  self.assertEqual(relay_quotes([q],[g],t(0)),[])
  self.assertEqual(relay_quotes([q],[g],t(2)),[])
  obs=datetime(2026,12,11,1,tzinfo=timezone.utc)
  self.assertEqual(len(relay_quotes([q],[g],obs)),2)
 def test_prop_point_and_grading(self):
  p=dict(event_id='e1',id='p1',name='Test Name',team='NE',passing_yards=200)
  x=dict(event_id='e1',player_id='p1',player='Test Name',book='draftkings',market='player_pass_yds',line=200,over=-110,under=-110,quote_at='2026-12-11T00:40:00Z',observed_at='2026-12-11T00:45:00Z',phase='pregame',source='https://example.com')
  self.assertEqual(verified_props([x],[dict(g,status='final')],[p],t(2))[0]['result'],'push')
  self.assertEqual(verified_props([dict(x,phase='live'),dict(x,under=None),dict(x,observed_at='2026-12-11T01:30:00Z')],[g],[p],t(2)),[])
if __name__=='__main__':unittest.main()
