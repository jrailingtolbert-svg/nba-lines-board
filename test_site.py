import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
from build_site import parse_props, week, paper_state, archive_dk_props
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
    def test_archive_dedup_pregame_and_old_rows(self):
        key="2026-12-05:BOS@DET";g={key:dict(start="2026-12-06T00:30:00Z",state="pre")}
        q={key:dict(source="https://moonshotparlays.com/props/nba/celtics-vs-pistons/",
                    quote="2026-12-05T19:00:00Z",seen="2026-12-05T20:00:00Z",
                    rows=[dict(player="Jayson Tatum",team="BOS",market="Points",line=25.5,prices={"O":-110})])}
        now=datetime.fromisoformat("2026-12-05T20:05:00+00:00")
        late=datetime.fromisoformat("2026-12-06T00:45:00+00:00")
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            def check(when):return archive_dk_props(root/"state",root/"out",q,g,when,{key}).get(key)
            self.assertEqual(check(now),1)
            self.assertEqual(check(now),1)
            q[key]["rows"][0]["line"]=26.5
            self.assertEqual(check(now),2)
            q[key]["seen"]="2026-12-06T00:35:00Z";q[key]["rows"][0]["line"]=27.5
            self.assertEqual(check(late),2)
            self.assertTrue((root/"out/prop-history/2026-12-05.json").exists())
if __name__=="__main__":unittest.main()
