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

    def test_box_reuses_original_prop_distribution_and_handles_missing(self):
        quote=prop()
        games=[{"date":f"2026-11-{20+i:02d}","player_name":"Jayson Tatum","PTS":12+i,"MIN":28} for i in range(8)]
        # Same-day data is not eligible, even if a source includes it.
        games += [{"date":"2026-12-05","player_name":"Jayson Tatum","PTS":500,"MIN":48}]
        other=[{"date":f"2026-11-{20+i:02d}","player_name":"No Quote Player","PTS":7} for i in range(8)]
        injured=[{"date":f"2026-11-{20+i:02d}","player_name":"Out Player","PTS":21} for i in range(8)]
        history={"BOS":{"jaysontatum":games,"noquoteplayer":other,"outplayer":injured}}
        g=self.game([quote])
        inj={"teams":{"BOS":{"players":[{"player":"Out Player","status":"Out"}]}}}
        r=simulate_game(g,injuries=inj,player_history=history)
        rows={p["player"]:p for p in r["box_score"]["BOS"]}
        self.assertEqual(rows["Jayson Tatum"]["stats"]["PTS"],r["player_props"][0]["projected"])
        self.assertEqual(rows["Jayson Tatum"]["stats"]["MIN"],28)
        self.assertNotIn("AST",rows["Jayson Tatum"]["stats"])
        self.assertLess(rows["Jayson Tatum"]["stats"]["PTS"],20)
        self.assertEqual(rows["No Quote Player"]["stats"]["PTS"],7)
        self.assertEqual(rows["Out Player"]["stats"],{})
        self.assertTrue(rows["Out Player"]["out"])
        self.assertEqual(r["score"],simulate_game(g)["score"])

    def test_box_market_fallback_requires_a_pair(self):
        g=self.game([prop(p="Paired"),prop(p="Unpaired",prices={"O":-120})])
        r=simulate_game(g)
        rows={p["player"]:p for p in r["box_score"]["BOS"]}
        self.assertEqual(rows["Paired"]["basis"]["PTS"],"market_only_reference")
        self.assertEqual(rows["Paired"]["stats"]["PTS"],r["player_props"][0]["projected"])
        self.assertNotIn("PTS",rows["Unpaired"]["stats"])

    def test_no_anchors_do_not_invent_numbers(self):
        r=simulate_game(dict(id="g",home="DET",away="BOS",lines=[], props={"rows":[]}))
        self.assertIsNone(r["score"])
        self.assertEqual(r["game_lines"],[])




if __name__ == "__main__":
    unittest.main()

