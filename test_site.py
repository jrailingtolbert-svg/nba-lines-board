import unittest
from datetime import datetime,timezone
from build_site import parse_props, week, paper_state
class SiteTests(unittest.TestCase):
    def test_week(self):
        self.assertEqual(week("2026-12-05"),7)
        self.assertEqual(week("2026-12-07"),8)
    def test_props_and_book_boundary(self):
        h="""<p class="lede">Boston Celtics at Detroit Pistons, tip-off Sat, Dec 5 at 4:40 PM PT. 2 player props with DraftKings' price both ways. Lines pulled Sat, Dec 5 at 8:41 AM PT.</p>
        <h2>Every Celtics vs Pistons prop</h2><h3>Jayson Tatum <span class="tm">BOS</span><span class="tag">return</span></h3><table>
        <tr><td>Points 25.5</td><td>O -123<br>U -104</td><td>O -113</td></tr>
        <tr><td>Assists 3.5</td><td>O -135<br>U none</td></tr></table></main>"""
        now=datetime(2026,12,5,19,52,tzinfo=timezone.utc)
        k,d=parse_props(h,"https://moonshotparlays.com/props/nba/celtics-vs-pistons/",now)
        self.assertEqual(k,"2026-12-05:BOS@DET")
        self.assertEqual(len(d["rows"]),2)
        self.assertEqual(d["rows"][0]["player"],"Jayson Tatum")
        self.assertEqual(d["rows"][0]["prices"],{"O":-123,"U":-104})
        self.assertEqual(d["rows"][1]["prices"],{"O":-135})
        self.assertRaises(ValueError,parse_props,h.replace("DraftKings","Underdog"),"https://unit.test",now)
    def test_frozen_paper_settlement(self):
        m=dict(side="DET",line=5.5,price=-109,market="spreads",stake=1,real_wager=False,result="PENDING")
        g=dict(home="DET",away="BOS",hp=103,ap=108,state="post")
        paper=paper_state({"paper":[m,{**m,"real_wager":True}]},g)["paper"]
        self.assertEqual(len(paper),1)
        self.assertEqual(paper[0]["result"],"W")
        self.assertEqual(paper[0]["units"],0.917431)
        self.assertEqual(m["result"],"PENDING")
if __name__=="__main__":unittest.main()
