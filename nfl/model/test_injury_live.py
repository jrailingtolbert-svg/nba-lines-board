import json, unittest
from pathlib import Path
import pandas as pd
from injury_live import BASE_FIELDS,parse_reports,overlay,exposures

AT=pd.Timestamp('2026-12-09T09:00Z')
ID='2026_14_MIN_NE'
URL='https://www.nfl.com/news/nfl-week-14-injury-report'
FIT=json.loads(Path(__file__).with_name('injury_remaining_fit.json').read_text())
def game():
    return dict(zip(BASE_FIELDS,(3.,40.,21.5,18.5,.59,.407,.003,13.,13.,-13.66,19.66,23.34,56.66)),
                id=ID,home='NE',away='MIN',kickoff_utc='2026-12-11T01:15:00Z',season=2026)
def row(team,statuses=None,stamp='2026-12-08T23:45:00Z',url=URL):
    return dict(team=team,known_at_utc=stamp,source=url,statuses=statuses or [])
def manifest(*r):return {'games':{ID:{'reports':r}}}
def status(status,player='Andrew Van Ginkel',**kwargs):return dict(status=status,player=player,**kwargs)
PID='00-0035272'
IDENTITY={('MIN','andrewvanginkel'):(PID,'FRONT')}
MEM={'MIN':[(pd.Timestamp('2026-11-15').date(),2026,{PID:('FRONT',.8)}),
            (pd.Timestamp('2026-11-22').date(),2026,{PID:('FRONT',.8)}),
            (pd.Timestamp('2026-12-04').date(),2026,{})],
     'NE':[(pd.Timestamp('2026-12-03').date(),2026,{})]}
class TestInjuryLive(unittest.TestCase):
    def test_bad_source_future_and_no_timezone_do_not_establish_coverage(self):
        reports=parse_reports(game(),manifest(row('NE',url='http://nfl.com/x'),row('NE',url='https://nfl.com.evil.com/x'),
                             row('NE',stamp='2026-12-10T09:00:00Z'),row('NE',stamp='2026-12-08T23:45:00'),
                             row('NE',stamp='2026-12-11T01:15:00Z'),row('MIN')),AT)
        self.assertEqual(set(reports),{'MIN'})
    def test_confirmed_out_and_dnp(self):
        g=game(); reports=parse_reports(g,manifest(row('NE',[status('DNP','Drake Maye')]),
                                                    row('MIN',[status('IR',gsis_id=PID)])),AT)
        overlay(g,reports,MEM,IDENTITY,FIT)
        self.assertEqual(g['injury']['status'],'applied')
        self.assertEqual(g['injury']['mapped_confirmed_out'],1)
        self.assertEqual(g['injury']['baseline']['projected_margin'],3.)
        self.assertGreater(g['projected_margin'],3.)
        self.assertEqual(g['injury']['scope'],'moneyline_and_spread_only')
        self.assertEqual(g['injury']['delta_total'],0.)
        for k in ('projected_total','total_p10','total_p90'):
            self.assertEqual(g[k],game()[k])
        self.assertAlmostEqual(g['projected_home']+g['projected_away'],game()['projected_total'])
        self.assertFalse(next(p for p in g['injury']['players'] if p['team']=='NE')['confirmed_out'])
        self.assertAlmostEqual(g['p_home']+g['p_tie']+g['p_away'],1.)
    def test_out_absorbed_and_no_phantom_adjustment(self):
        _,healthy,rolling=exposures(MEM['MIN'],2026,PID)
        self.assertLess(rolling,healthy)
        for other,inj in ((None,status('IR')),(row('NE'),status('Questionable')),
                          (row('NE'),status('IR',gsis_id='00-0000000'))):
            g=game()
            reports=parse_reports(g,manifest(*([other] if other else []),row('MIN',[inj])),AT)
            overlay(g,reports,MEM,IDENTITY,FIT)
            self.assertEqual(g['projected_margin'],3.)
            self.assertNotEqual(g['injury']['status'],'applied')
    def test_latest_status_controls_and_missing_snap_falls_back(self):
        g=game()
        reports=parse_reports(g,manifest(row('NE'),row('MIN',[status('IR')],stamp='2026-12-08T17:38:00Z'),
                                          row('MIN',[status('Active')])),AT)
        overlay(g,reports,MEM,IDENTITY,FIT)
        self.assertEqual(g['injury']['status'],'no_confirmed_out')
        self.assertEqual(g['projected_margin'],3.)
        overlay(g,reports,{},IDENTITY,FIT)
        self.assertEqual(g['injury']['status'],'snap_history_unavailable')
