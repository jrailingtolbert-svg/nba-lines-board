from datetime import date,timedelta
from random import Random
import unittest
from role_engine import *

D=date(2026,12,5)

def sample(team):
    rows={}
    games=[]
    for n in range(1,15):
        day=(D-timedelta(days=n)).isoformat()
        games.append(dict(date=day,points=112,opp_points=108,possessions=100,off_rating=112,def_rating=108))
    for i in range(11):
        minutes=32 if i<5 else 16 if i<10 else 6
        rows[f"p{i}"]=[dict(date=g["date"],MIN=minutes,PTS=minutes*(1.4 if i==0 else .47),FGA=minutes*.43,FTA=2,TO=1,AST=2,REB=4,FTM=1)
            for g in games]
    return dict(players=rows,current_roster=list(rows),games=games,back_to_back=True,rest_days=0)

class TestRoles(unittest.TestCase):
    def test_out_sit_and_reallocation(self):
        report={"H":{"status":"submitted","players":[{"player":"p0","status":"Out"},{"player":"p1","status":"Questionable"}]}}
        data=dict(teams={"H":sample("H"),"A":sample("A")},cup_stage="quarterfinal")
        x=with_draws(matchup(data,D,"H","A",report), "H","A",1000,spread=-5.5,total=220)
        self.assertEqual(x["cup_stage"],"quarterfinal")
        play,sit=x["cases"]
        self.assertEqual(play["mode"],"uncertain_play")
        self.assertEqual(sit["mode"],"uncertain_sit")
        for c in (play,sit):
            t=c["teams"]["H"]
            self.assertAlmostEqual(sum(x["minutes"] for x in t["players"]),240)
            self.assertNotIn("p0",[x["name"] for x in t["players"]])
            self.assertTrue(c["score"]["home_win"]>0)
            self.assertIsNone(t["players"][0]["projected"]["FOUR_POINT_PLAYS"])
        self.assertNotIn("p1",[x["name"] for x in sit["teams"]["H"]["players"]])
        self.assertIsNone(play["teams"]["A"]["rotation_points_delta"])
    def test_same_day_block_and_zone_guard(self):
        a=sample("A"); a["players"]["p0"].append(dict(date=D.isoformat(),MIN=60,PTS=999,FGA=60,FTA=10,TO=0))
        row=profile(a["players"]["p0"],D)
        self.assertEqual(row["games"],14)
        self.assertLess(row["efficiency"],4)
        self.assertEqual(matchup({},D,"H","A")["cases"],[])
        self.assertTrue(all(x!=y for x,y in score_draws(111,109,Random(4),500)))
if __name__=="__main__":
    unittest.main()
