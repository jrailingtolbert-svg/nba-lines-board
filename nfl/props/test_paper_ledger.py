import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import pandas as pd
from paper_ledger import availability, candidate, collect, latest_eligibles, settle, summarize

T=datetime(2026,12,13,18,tzinfo=timezone.utc)
N=T-timedelta(hours=1)
E="2026_14_MIN_NE"
Q=dict(book="DraftKings",source="DraftKings screen recording",phase="first_observed",period="full_game",team="NE",market="Receiving Yards",player="Pat Receiver",line=39.5,over=-110,under=-110,observed_at=(N-timedelta(minutes=2)).isoformat())
G=SimpleNamespace(game_id=E,season=2026,week=14,home_team="NE",away_team="MIN",tip=T,final=False)
DATA=pd.DataFrame([vars(G)])
SAFE={"games":{E:{"reports":[dict(team=t,known_at_utc=(N-timedelta(minutes=15)).isoformat(),source="https://www.patriots.com/news/week-14-inactives-vikings-at-patriots",statuses=[{"player":"Another Person "+t,"status":"Inactive"}]) for t in ("NE","MIN")]}}}
DRAW=np.array([40.0]*7+[30.0]*3)
ROW=dict(player="Pat Receiver",player_id="01",team="NE",position="WR",market="Receiving Yards",history_games=8,basis="volume_efficiency_monte_carlo")

class PaperTest(unittest.TestCase):
    def test_exact_and_pregame(self):
        k=("NE","patreceiver","Receiving Yards")
        self.assertEqual(latest_eligibles([Q],G,N)[k][1:],(39.5,-110,-110))
        self.assertFalse(latest_eligibles([Q],G,T-timedelta(minutes=2)))
        self.assertFalse(latest_eligibles([dict(Q,under=None)],G,N))
        self.assertFalse(latest_eligibles([dict(Q,source="PropLine")],G,N))
        q=dict(Q,line=40.5,observed_at=(N-timedelta(minutes=1)).isoformat())
        self.assertFalse(latest_eligibles([Q,q],G,N))
        self.assertEqual(latest_eligibles([Q,dict(q,phase="pregame_followup")],G,N)[k][1],40.5)

    def test_condition_on_no_push_and_price(self):
        strong={"p_over":.60,"p_under":.30,"p_push":.10}
        self.assertEqual(candidate((N,40,-110,-110),strong)[1],"Over")
        self.assertIsNone(candidate((N,40,-200,-200),strong))
        self.assertIsNone(candidate((N,40,-110,-110),{"p_over":.54,"p_under":.46,"p_push":0.}))

    def test_lock_after_activation_and_do_not_duplicate(self):
        def sim(*args,price_observer=None,**kw):price_observer(G,ROW,DRAW)
        args=(DATA,[],[],{"games":{E:[Q]}},SAFE,N,N-timedelta(days=1))
        with patch("paper_ledger.run",side_effect=sim):
            row,=collect(*args,[],lambda:N)
            self.assertEqual((row["side"],row["price"],row["real_wager"],row["result"]),("Over",-110,False,"PENDING"))
            self.assertFalse(collect(*args,[row],lambda:N))
            self.assertFalse(collect(*args,[],lambda:T-timedelta(minutes=1)))
            self.assertFalse(collect(*args[:4],{},*args[5:],[],lambda:N))

    def test_must_have_named_qb(self):
        q=dict(Q,market="Passing Attempts",line=29.5)
        def sim(*args,price_observer=None,**kw):price_observer(G,dict(ROW,position="QB",market="Passing Attempts"),DRAW)
        args=(DATA,[],[],{"games":{E:[q]}},SAFE,N,N-timedelta(days=1),[],lambda:N)
        with patch("paper_ledger.run",side_effect=sim):
            self.assertFalse(collect(*args))

    def test_settles_at_locked_unit_and_does_not_guess_DNP(self):
        d=DATA.copy();d["final"]=True
        p=pd.DataFrame([dict(game_id=E,player_id="01",team="NE",receiving_yards=40)])
        base=dict(event_id=E,player_id="01",player="Pat Receiver",team="NE",market="Receiving Yards",result="PENDING",side="Over",line=39.5,price=-125,season=2026,week=14)
        picks=[base.copy(),dict(base,player_id="02",player="Other Receiver"),dict(base,line=40)]
        settle(picks,d,p,SAFE,T+timedelta(hours=40))
        self.assertEqual([r["result"] for r in picks],["W","UNMATCHED","PUSH"])
        self.assertEqual(picks[0]["units"],.8)
        self.assertEqual(summarize(picks)[0]["units"],.8)

if __name__=="__main__":unittest.main()
