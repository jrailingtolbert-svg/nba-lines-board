import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from nfl_epa import (aggregate_plays, american, conditional_over, forecast, sharp_benchmark, simulate_scores, walk_schedule)


class TestNFLModel(unittest.TestCase):
    def test_fourth_quarter_and_play_classification(self):
        t=pd.DataFrame([
            ("a",1,"GB","CHI","run",0,2.,.97,4),
            ("a",2,"GB","CHI","run",0,1.,.97,3),
            ("a",3,"GB","CHI","run",1,-2.,.50,4), # QB scramble is a dropback.
            ("a",4,"CHI","GB","punt",0,5.,.50,4),
            ("a",5,"CHI","GB","pass",1,-8.,.50,2),
            ("a",5,"CHI","GB","pass",1,10.,.50,2),
        ],columns=["game_id","play_id","posteam","defteam","play_type","qb_dropback","epa","wp","qtr"])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"pbp.parquet";t.to_parquet(path)
            x=aggregate_plays(path).set_index(["posteam","kind"])
        self.assertEqual(len(x),3)
        self.assertEqual(x.loc[("GB","rush"),"epa"],1)
        self.assertEqual(x.loc[("GB","pass"),"epa"],-2)
        self.assertEqual(x.loc[("CHI","pass"),"epa"],-7)

    def test_same_day_games_cannot_update_pregame_features(self):
        r=[
            dict(game_id=gid,season=2026,week=4,gameday=day,kickoff=pd.Timestamp(day+"T19:00:00Z"),
                 home_team="GB",away_team="CHI",away_score=a,home_score=h,location="Home",away_rest=7,home_rest=7,
                 div_game=1,roof="outdoors",home_moneyline=10000,spread_line=50)
            for gid,day,a,h in [("a","2026-10-01",10,40),("b","2026-10-01",17,20),("c","2026-10-02",None,None)]]
        plots=pd.DataFrame([dict(game_id="a",posteam="GB",defteam="CHI",kind="pass",n=50,epa=.5,success=.8)])
        complete,future=walk_schedule(pd.DataFrame(r),plots,pd.Timestamp("2026-10-02T15:00:00Z"))
        self.assertEqual(complete[0]["features"],complete[1]["features"])
        self.assertGreater(future[0]["features"]["pass_epa_off_diff"],0)
        self.assertNotIn("home_moneyline",future[0]["features"])
        self.assertNotIn("spread_line",future[0]["features"])

    def test_sharp_requires_paired_official_pregame_quotes(self):
        game=dict(id="a",kickoff_utc="2025-09-07T17:00:00Z",margin=6,total=48,
                  projected_margin=3.,projected_total=47.,margin_sd=13.,total_sd=13.,
                  p_home=.6,p_away=.398,p_tie=.002)
        x=dict(game_id="a",book="pinnacle",market="moneyline",side="home",line=None,american=-120,
               quote_time_utc="2025-09-07T16:58:00Z",observed_at_utc="2025-09-07T16:59:00Z",
               is_official_close=True,phase="prematch")
        y={**x,"side":"away","american":110}
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"lines.csv"
            pd.DataFrame([x,y]).to_csv(path,index=False)
            s=sharp_benchmark(path,[game])
            self.assertEqual(s["verified_pairs"],1)
            market_p=american(-120)/(american(-120)+american(110))
            self.assertAlmostEqual(s["results"][0]["close"]["brier"],(1-market_p)**2)
            invalids=({**y,"phase":"live"},{**y,"book":"draftkings"},{**y,"is_official_close":False},
                      {**y,"observed_at_utc":"2025-09-07T17:00:00Z"},
                      {**y,"quote_time_utc":"2025-09-07T15:00:00Z"},
                      {**y,"quote_time_utc":"2025-09-07T16:58:00"})
            for invalid in invalids:
                pd.DataFrame([x,invalid]).to_csv(path,index=False)
                self.assertEqual(sharp_benchmark(path,[game])["verified_pairs"],0)
        self.assertAlmostEqual(conditional_over(45.,13.,45.),.5)
        self.assertAlmostEqual(american(200),1/3)

    def test_simulator_is_deterministic_and_conserves_probabilities(self):
        game=dict(id="a",projected_margin=4.,projected_total=45.)
        errors=np.array([[-5,-1],[2,3],[0,-1],[8,5],[-3,-2]],dtype=float)
        x=simulate_scores(game,errors)
        self.assertEqual(x,simulate_scores(game,errors))
        self.assertAlmostEqual(x["p_home"]+x["p_away"]+x["p_tie"],1)
        self.assertLessEqual(x["total_p10"],x["total_p90"])

if __name__=="__main__":unittest.main()
