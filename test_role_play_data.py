import unittest
from datetime import date

import role_play_data as m


def event(i,t,typ,sub=None,team="A",p="1",value=None,made=False,x=0,y=10,period=1):
    shot=typ in ("Made Shot","Missed Shot","Heave")
    return dict(action_id=i,period=period,time=t,team_id=team,person_id=p,action_type=typ,
                sub_type=sub,shot_result=("Made" if made else "Missed") if shot or typ=="Free Throw" else None,
                is_field_goal=shot,shot_value=value,x=x,y=y,
                pts=(value or 1) if made else 0,home_score=0,away_score=0)


class Plays(unittest.TestCase):
    def test_shot_boundaries_and_unknown(self):
        self.assertEqual(m._zone(event(1,5,"Made Shot",value=2,x=80,y=137,made=True)),"paint")
        self.assertEqual(m._zone(event(1,5,"Made Shot",value=2,x=-80,y=-52,made=True)),"paint")
        self.assertEqual(m._zone(event(1,5,"Made Shot",value=2,x=-80,y=-53,made=True)),"outside")
        self.assertEqual(m._zone(event(1,5,"Made Shot",value=2,x=-81,y=137,made=True)),"outside")
        self.assertEqual(m._zone(event(1,5,"Made Shot",value=2,x=-80,y=138,made=True)),"outside")
        self.assertEqual(m._zone(event(1,5,"Made Shot",value=3,x=None,y=None,made=True)),"outside")
        self.assertIsNone(m._zone(event(1,5,"Made Shot",value=2,x=None,y=0,made=True)))

    def test_four_point_conversion_requires_same_shooter_and_foul(self):
        for shooter,foul,ft_label in (("1","Shooting","Free Throw 1 of 1"),
                                      ("3","Shooting","Free Throw 1 of 1"),
                                      ("1","Personal","Free Throw 1 of 1"),
                                      ("1","Shooting","Free Throw 1 of 3")):
            rows=[event(1,5,"Made Shot",value=3,made=True),
                  event(2,5,"Foul",foul,team="B",p="2"),
                  event(3,5,"Substitution",None,team="B",p="4"),
                  event(4,5,"Free Throw",ft_label,p=shooter,made=True)]
            c=m._ancillary(rows,{"A","B"})
            want=int(shooter=="1" and foul=="Shooting" and ft_label.endswith("of 1"))
            self.assertEqual(c["A",None]["four_point_plays"],want)
            self.assertEqual(c["A","1"]["four_point_plays"],want)
            rows[-1]["time"]=6
            self.assertEqual(m._ancillary(rows,{"A","B"})["A",None]["four_point_plays"],0)

    def test_offensive_turnover_not_duplicate_and_ambiguous_counts_separate(self):
        r=[event(1,5,"Foul","Offensive Charge"),event(2,5,"Turnover","Offensive Foul"),
           event(3,7,"Foul","Shooting"),event(4,7,"Foul","Loose Ball"),
           event(5,7,"Foul","Technical")]
        c=m._ancillary(r,{"A","B"})["A","1"]
        box=dict(fga=0,fgm=0,fg3a=0,fg3m=0,ftm=0,fta=0,pf=3)
        a=m._reconcile(c,box)
        self.assertEqual([a[k] for k in m.EVENT_STATS],[0,1,1,1,1])
        self.assertTrue(a["coverage"]["foul_split_verified"])

    def test_mismatched_pbp_never_zero_fills_missing_events(self):
        c=m._ancillary([event(1,5,"Made Shot",value=3,made=True)],{"A","B"})["A",None]
        box=dict(fga=2,fgm=1,fg3a=1,fg3m=1,ftm=1,fta=2,pf=4)
        a=m._reconcile(c,box)
        self.assertIsNone(a["offense"]); self.assertIsNone(a["four_point_plays"])
        self.assertIsNone(a["offensive_fouls"]); self.assertEqual(a["ftm"],1)

    def test_unknown_shot_location_suppresses_entire_zone_split(self):
        c=m._ancillary([event(1,5,"Made Shot",value=2,made=True,x=None)],{"A","B"})["A",None]
        a=m._reconcile(c,dict(fga=1,fgm=1,fg3a=0,fg3m=0,ftm=0,fta=0,pf=0))
        self.assertIsNone(a["offense"]); self.assertEqual(a["coverage"]["unlocated_attempts"],1)

    def test_partial_game_not_eligible(self):
        self.assertIsNone(m._game({"home_team_id":"A","away_team_id":"B"}, [event(1,5,"Foul")],
                                  {"A":{},"B":{}},{},{"A":"ATL","B":"BOS"},{}))

    def test_aggregate_weighting_and_cutoff(self):
        def r(date,ps,att,fta,n):
            offense={z:dict(attempts=att,points=ps) for z in m.ZONES}
            pl={"1":dict(name="X",offense=offense,ftm=fta,fta=fta)}
            return dict(id=date,date=date,teams={"BOS":dict(offense=offense,defense=None,
                                points=ps,fta=fta,players=pl,offensive_fouls=n)})
        games=[r("2026-11-02",10,10,2,0),r("2026-11-03",10,5,None,None),r("2026-12-06",200,20,7,1),
               r("2026-02-03",10,10,2,3)]
        b=m.for_game(games,date(2026,12,6))["BOS"]
        self.assertEqual(b["games"],2)
        self.assertAlmostEqual(b["offense"]["paint"]["points_per_attempt"],20/15,places=5)
        self.assertIsNone(b["defense"]["paint"]["points_per_attempt"])
        self.assertEqual(b["averages"]["offensive_fouls"],dict(games=1,total=0,per_game=0))
        self.assertEqual(b["players"]["1"]["averages"]["fta"],dict(games=1,total=2,per_game=2))

if __name__=="__main__":
    unittest.main()
