import unittest
from slate_simulator import simulate_game

def row(market, sides, book="draftkings"):
    return dict(book=book, market=market, quote="2026-12-05T19:49:00Z",
                sides=[dict(side=team,line=line,american=price) for team,line,price in sides])

def prop(p="Jayson Tatum",market="Points",line=25.5,prices=None):
    return dict(player=p,team="BOS",market=market,line=line,prices=prices if prices is not None else dict(O=-110,U=-110))

class SimulatorTests(unittest.TestCase):
    def game(self, props=(), und=()):
        return dict(id="2026-12-05:BOS@DET", date="2026-12-05", home="DET",away="BOS",props={"rows":list(props)},other_props=list(und),
            lines=[row("h2h",[("DET",None,150),("BOS",None,-170)]),
                   row("spreads",[("DET",4.5,-110),("BOS",-4.5,-110)]),
                   row("totals",[("over",220,-110),("under",220,-110)]),
                   row("alternate_spreads",[("DET",7.5,-180),("BOS",-7.5,160)])])

    def test_complement_price_push_and_stable(self):
        g=self.game()
        result=simulate_game(g)
        self.assertEqual(result,simulate_game(g))
        self.assertEqual(result["score"]["anchor_book"],"draftkings")
        ml_a,ml_b,spread,_,over,under,alt,_=result["game_lines"]
        self.assertEqual(ml_a["p_push"],0)
        self.assertGreater(ml_b["p_win"],0.5)
        self.assertAlmostEqual(over["p_win"]+under["p_win"]+over["p_push"],1,places=5)
        self.assertGreater(over["p_push"],0)
        self.assertGreater(alt["p_win"],spread["p_win"])

    def test_dnp_and_market_only(self):
        g=self.game([prop(),prop(p="Injured Name"),prop(p="Given No Quote",prices={"O":100}),
                     prop(p="Unsupported",market="Player dunks")],[prop()])
        r=simulate_game(g,injuries={"teams":{"BOS":{"players":[{"player":"Injured Name","status":"Out"}]}}})
        p=r["player_props"]
        self.assertEqual(p[0]["status"],"market_only_reference")
        self.assertAlmostEqual(p[0]["p_over"],0.5,delta=0.025)
        self.assertEqual(p[1]["status"],"out_no_projection")
        self.assertEqual(p[2]["status"],"unpriced_no_history_or_two_sided_quote")
        self.assertEqual(p[3]["status"],"unpriced_unsupported")
        self.assertIsNone(p[4]["p_over"])

    def test_empirical_combo_history_and_no_leak(self):
        props=[prop(market="Points + Rebounds",line=25),prop(market="PRA",line=30)]
        r=simulate_game(self.game(props,props),player_history={"BOS":{"jaysontatum":
            [{"PTS":20,"REB":5,"AST":6}]*9+[{"PTS":90,"REB":30,"AST":30,"date":"2026-12-05"}]}})
        for p in r["player_props"]:
            self.assertEqual(p["history_n"],9)
            self.assertEqual(p["status"],"recent_game_history")
        self.assertEqual(r["player_props"][0]["p_push"],1)
        self.assertEqual(r["player_props"][1]["p_over"],1)

    def test_no_anchors_do_not_invent_numbers(self):
        r=simulate_game(dict(id="g",home="DET",away="BOS",lines=[], props={"rows":[]}))
        self.assertIsNone(r["score"])
        self.assertEqual(r["game_lines"],[])



class LineupScenarios(unittest.TestCase):
    def test_matching_lineups_and_stale_guard(self):
        from slate_simulator import _lineup_scenarios
        game = {"id":"2026-12-13:A@B","date":"2026-12-13","away":"A","home":"B"}
        report = dict(status="available",freshness="fresh",teams={
            "A":{"status":"submitted","players":[{"player":"Alpha Player","status":"Questionable"},
                                                 {"player":"Beta Player","status":"Out"}]},
            "B":{"status":"confirmed_clear","players":[]}})
        roster = {str(i):{"PTS":10,"MIN":30} for i in range(8)}
        def rows(alpha=False,beta=False):
            r = dict(roster)
            for key, name, points in [("0","alphaplayer",30),("1","betaplayer",50)]:
                if (alpha if key=="0" else beta):
                    r.pop(key);r[name]={"PTS":points,"MIN":30}
            return r
        history = {"_lineup_games":{"A":{f"2026-12-{i:02}": rows(i<=5,i==11) for i in range(1,14)},
                                    "B":{f"2026-12-{i:02}":rows() for i in range(1,13)}}}
        out = _lineup_scenarios(game, report, history, 40)
        play,sit=out["scenarios"]
        self.assertEqual((play["teams"][0]["games"],sit["teams"][0]["games"]),(0,1))
        self.assertIsNone(play["score"])
        # Add an earlier verified game played by Beta; keep it out of the scenarios.
        history["_lineup_games"]["A"]["2026-11-30"]=rows(beta=True)
        play,sit=_lineup_scenarios(game,report,history,40)["scenarios"]
        self.assertEqual(play["teams"][0]["points"],100)
        self.assertEqual(sit["teams"][0]["games"],6)
        self.assertEqual(sit["score"]["total_mean"],160)
        self.assertEqual(_lineup_scenarios(game,{**report,"freshness":"stale"},history,40)["status"],"report_not_fresh")

if __name__ == "__main__":
    unittest.main()
