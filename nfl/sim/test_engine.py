import unittest
import numpy as np
from engine import design, player_profiles, game, summarize_sample, ended_periods

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.m=dict(coeff=np.zeros(11),inter=.35,air=np.arange(-2,31),yac=np.resize(np.arange(-1,13),33),
          rush=np.array([-5,-2,0,1,2,3,4,5,10,30]),go=np.full((4,4),.23),fg=(2.6,-.85),
          sack=.065,int_rate=.025,catch=.67,pass_fumble=.006,rush_fumble=.006,oob=.12,touchback=.4,xp=.94)
        self.g=dict(id='2026_14_AAA_BBB',home='BBB',away='AAA',week=14,season=2026,kickoff_utc='2026-12-13T20:00:00Z')
    def test_seeded_games_terminate_and_score_accounting(self):
        one=game(self.m,self.g,[],320,717,keep_players=False)
        two=game(self.m,self.g,[],320,717,keep_players=False)
        self.assertEqual(one,two)
        self.assertAlmostEqual(one['p_home']+one['p_away']+one['p_tie'],1)
        self.assertAlmostEqual(one['projected_total'],one['projected_home']+one['projected_away'])
        self.assertAlmostEqual(one['projected_margin'],one['projected_home']-one['projected_away'])
        self.assertGreaterEqual(one['p_overtime'],one['p_tie'])
        self.assertLess(one['metrics']['turnovers'],one['metrics']['plays'])
        for x in one['ranges'].values():self.assertEqual(x,sorted(x))
    def test_period_end_masks_do_not_cascade(self):
        quarter=np.array([1,2,3,4,5])
        next_quarter,half,reg,ot=ended_periods(quarter,np.arange(5))
        quarter[next_quarter]+=1
        self.assertEqual(next_quarter.tolist(),[0,2])
        self.assertEqual(half.tolist(),[1])
        self.assertEqual(reg.tolist(),[3])
        self.assertEqual(ot.tolist(),[4])
    def test_profile_excludes_same_week_and_lists_unassigned(self):
        rows=[dict(id='1',name='Played',position='WR',team='AAA',season=2026,week=13,targets=9),
              dict(id='2',name='Future',position='WR',team='AAA',season=2026,week=14,targets=20)]
        a,b=player_profiles(rows,['AAA','BBB'],2026,14)
        self.assertEqual(a[0],['Played','Other / unassigned'])
        self.assertEqual(b[0],['Other / unassigned'])
        self.assertEqual(a[1][0,1],9)
    def test_opportunity_output_even_without_market(self):
        rows=[dict(id='1',name='QB A',position='QB',team='AAA',season=2026,week=13,attempts=33),
              dict(id='2',name='WR A',position='WR',team='AAA',season=2026,week=13,targets=13),
              dict(id='3',name='RB A',position='RB',team='AAA',season=2026,week=13,carries=22)]
        out=game(self.m,self.g,rows,300,7)
        self.assertTrue(any(p['player']=='WR A' and p['market']=='Receiving Yards' for p in out['players']))
        self.assertTrue(any(p['player']=='RB A' and p['market']=='Rushing Yards' for p in out['players']))
        self.assertTrue(all('p_over' not in p for p in out['players']))

if __name__=='__main__':unittest.main()
