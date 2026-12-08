from datetime import datetime, timezone
import unittest
import numpy as np
import pandas as pd
from nfl_props import (odds_panels, selection_probabilities, crps, team_opportunities,
                       simulate_one, yrds, kickoff)

TIP=datetime(2026,12,13,18,tzinfo=timezone.utc)
FREEZE=datetime(2026,12,13,16,tzinfo=timezone.utc)
NAME="00-1234567"
BASE=dict(event_id="2026_14_GB_BUF",player_id=NAME,market="Rushing Attempts",
          line=13.5,book="pinnacle",source="example test source",phase="prematch",verified=True,
          is_main_line=True,is_close=True,close_verified=True,quoted_at="2026-12-13T15:55:00Z",
          observed_at="2026-12-13T15:57:00Z",over_american=-120,under_american=110)
def panels(rs,purpose="input"):
    return odds_panels(rs,BASE["event_id"],NAME,BASE["market"],13.5,TIP,FREEZE,purpose=purpose)

class PropTests(unittest.TestCase):
    def test_strict_exact_pair(self):
        cir={**BASE,"book":"circasports","over_american":-123}
        self.assertEqual(panels([BASE,cir])["books"],["circa","pinnacle"])
        for change in (dict(line=12.5),dict(player_id="bad"),dict(book="draftkings"),
                       dict(phase="live"),dict(verified=False),dict(is_main_line=None),
                       dict(under_american=None),dict(observed_at="2026-12-13T18:01:00Z"),
                       dict(observed_at="2026-12-13T16:01:00Z"),dict(quoted_at="2026-12-13T15:58:00Z")):
            self.assertIsNone(panels([BASE,{**cir,**change}]))
        self.assertIsNone(panels([BASE,{**cir,"close_verified":False}],"close"))
        self.assertEqual(panels([BASE,cir],"close")["books"],["circa","pinnacle"])
        self.assertIsNone(panels([BASE,cir,{**BASE,"over_american":-150},BASE]))
        self.assertIsNone(panels([cir,{**cir,"book":"circa"}]))

    def test_push_preserved_and_no_prior_remains_null(self):
        draws=[9,10,10,11,12]
        r=selection_probabilities(draws,10)
        self.assertEqual(r["p_push"],.4)
        self.assertIsNone(r["blend_p_over"])
        b=selection_probabilities(draws,10,{"p_over":.75})
        self.assertAlmostEqual(b["blend_p_over"]+b["blend_p_under"]+b["p_push"],1.)
        self.assertGreater(b["blend_p_over"],b["p_over"])

    def test_joint_allocator(self):
        rng=np.random.default_rng(17)
        game=["a","b","c"]
        team=pd.DataFrame(dict(game_id=game,carries=[28,30,24],attempts=[33,35,31],targets=[30,34,31]))
        runner=lambda name: pd.DataFrame(dict(game_id=game,position="RB",player_id=name,
              carries=[12,15,17],targets=[5,4,6],receptions=[3,3,5],attempts=0,
              passing_yards=0,rushing_yards=[48,72,59],receiving_yards=[27,31,45]))
        rr=[runner("one"),runner("two")]
        team_draw=np.tile([36,27,33],(1000,1))
        allocation=team_opportunities(rr,team,team_draw,rng)
        for k,j in [("carries",1),("targets",2)]:
            self.assertTrue(np.all(allocation["one"][k]+allocation["two"][k]<=team_draw[:,j]))
        draws=simulate_one(rr[0],allocation["one"],rng)
        self.assertTrue(np.all(draws["receptions"]<=draws["targets"]))
        self.assertTrue(np.all(draws["receiving_yards"][draws["receptions"]==0]==0))

    def test_crps_and_kickoff(self):
        self.assertAlmostEqual(crps(np.array([0,1,2]),1),2/9)
        self.assertEqual(kickoff("2026-12-13","13:00"),TIP)

if __name__=="__main__":unittest.main()
