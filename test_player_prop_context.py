from datetime import date
import unittest

from player_prop_context import PlayerPropContext

EVENT="2026-12-07:BKN@CHI"
DAY=date(2026,12,7)
TIP="2026-12-08T01:00:00Z"
PLAYERS=[dict(player_id=1,name="A. Player"),dict(player_id=2,name="B. Player"),
         dict(player_id=3,name="No Minutes"),dict(player_id=4,name="A. Pälyer")]
TEAMS=[dict(team_id=10,nba_abbrev="CHI"),dict(team_id=20,nba_abbrev="BKN")]

def box(p,t,pts,reb,day=DAY,mins=30,gid="0022600001"):
    return dict(player_id=p,team_id=t,opp_team_id=(10 if t==20 else 20),home=t==10,game_id=gid,
                game_date=day,min=mins,pts=pts,reb=reb)

def quote(line,prices=None,market="Points"):
    return dict(player="A. Player",team="CHI",market=market,line=line,
                prices={"O":-110,"U":-110} if prices is None else prices)

def snap(time, rows, **kw):
    return dict(book="draftkings",record_type="PREGAME_CAPTURE",seen=time,
                quote="2026-12-07T22:00:00Z",rows=rows,**kw)

def ctx(snaps, final=True, present=True):
    logs=[box(1,10,20,4),box(2,20,18,3),box(3,10,0,0,mins=0),
          box(1,20,27,9,date(2026,12,5),gid="0022600002"),
          box(1,10,31,5,date(2026,12,8),gid="0022600003")]
    return PlayerPropContext(PLAYERS,TEAMS,logs,
          {EVENT:dict(final=final,home="CHI",away="BKN",hp=20,ap=18,start=TIP)}, {EVENT:snaps} if present else {})

class ContextTests(unittest.TestCase):
    def test_season_uses_exact_line_and_keeps_trade_games(self):
        p=ctx([snap("2026-12-08T00:50:00Z",[quote(20)])])
        x=p.annotate(quote(24),date(2026,12,8))
        self.assertEqual(x["season"],dict(over=1,under=1,push=0))
        self.assertEqual(x["posted"],dict(over=0,under=0,push=1))
        self.assertEqual(p.annotate(quote(27),DAY)["season"],dict(over=0,under=0,push=1))
        self.assertEqual(p.annotate(quote(27),DAY)["posted"],dict(over=0,under=0,push=0))

    def test_latest_valid_pair_and_alias(self):
        p=ctx([snap("2026-12-07T23:30:00Z",[quote(30,market="Pts + Reb")]),
               snap("2026-12-08T00:50:00Z",[quote(22.5,market="Points + Rebounds")]),
               snap("2026-12-08T00:59:00Z",[quote(15,market="Pts + Reb"),quote(30,market="Points + Rebounds")]),
               snap("2026-12-08T01:00:00Z",[quote(35,market="Pts + Reb")])])
        self.assertEqual(p.annotate(quote(25,market="Pts + Reb"),date(2026,12,8))["posted"],
                         dict(over=1,under=0,push=0))

    def test_missing_or_ambiguous_lines_not_graded(self):
        p=ctx([snap("2026-12-08T00:50:00Z",[quote(18,{"O":-110}),quote(18,{"U":-110})])])
        self.assertEqual(p.annotate(quote(19),date(2026,12,8))["posted"],dict(over=0,under=0,push=0))
        self.assertIsNone(p.annotate({**quote(1),"player":"No Minutes"},date(2026,12,8))["season"])
        self.assertIsNone(ctx([],present=False).annotate(quote(1),date(2026,12,8))["posted"])
        p=ctx([snap("2026-12-08T00:50:00Z",[quote(18)])],final=False)
        self.assertEqual(p.annotate(quote(19),date(2026,12,8))["posted"],dict(over=0,under=0,push=0))

    def test_explicit_main_and_earliest_listed_tip(self):
        p=ctx([snap("2026-12-08T00:50:00Z",[{**quote(19),"is_main_line":True,"line_type_source":"provider_market_key"},
                                          {**quote(23),"is_main_line":False}]),
               snap("2026-12-08T00:59:00Z",[quote(22)],tip="2026-12-08T00:58:00Z")])
        self.assertEqual(p.annotate(quote(30),date(2026,12,8))["posted"],dict(over=1,under=0,push=0))

    def test_supplemental_observation_fills_only_missing_primary(self):
        source="https://thedropcoverage.com/api"
        time="2026-12-08T00:50:00Z"
        seen=dict(source=source,seen=time,record_type="PREGAME_SOURCE_OBSERVATION",
                  rows=[{**quote(22.5),"book":"draftkings","source":source,"observed_at_utc":time}])
        day=date(2026,12,8)
        self.assertEqual(ctx([seen,seen]).annotate(quote(30),day)["posted"],dict(over=0,under=1,push=0))
        primary=snap("2026-12-08T00:30:00Z",[quote(19.5)])
        self.assertEqual(ctx([seen,primary]).annotate(quote(30),day)["posted"],dict(over=1,under=0,push=0))
        for invalid in ({**seen,"seen":"2026-12-08T00:59:00Z"},
                        {**seen,"rows":[{**seen["rows"][0],"book":"fanduel"}]},
                        {**seen,"rows":[{**seen["rows"][0],"prices":{"O":-110}}]},
                        {**seen,"rows":[{**seen["rows"][0],"phase":"live"}]},
                        {**seen,"rows":[*seen["rows"],{**seen["rows"][0],"line":21.5}]}):
            self.assertEqual(ctx([invalid]).annotate(quote(30),day)["posted"],dict(over=0,under=0,push=0))
