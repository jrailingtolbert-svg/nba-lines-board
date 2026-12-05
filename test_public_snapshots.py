import unittest
from datetime import datetime, timezone
from public_snapshots import merge_props, normalize_drop

class PublicSnapshotsTest(unittest.TestCase):
    def test_match_book_and_keep_unknown_quote_time(self):
        now=datetime(2026,12,5,20,tzinfo=timezone.utc)
        schedule={"2026-12-05:BOS@DET":{"away":"BOS","home":"DET","state":"pre","start":"2026-12-06T00:30:00Z"}}
        row=dict(team="Boston",opp="Detroit",player="Jayson Tatum",stat="PRA",line=44.5,book="sportsbet",price_over=1.91,
                 us={"book":"draftkings","line":40.5,"price_over":1.91,"price_under":2.1,"edge":.9})
        other=dict(row,stat="PTS",us={"book":"fanduel","line":29.5,"price_over":1.91})
        x=normalize_drop({"slate_date":"2026-12-05","rows":[row,other,dict(row,opp="Portland")]},schedule,now)
        rows=x["2026-12-05:BOS@DET"]
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["prices"], {"O":-110,"U":110})
        self.assertIsNone(rows[0]["quote"])
        self.assertNotIn("edge",rows[0])
        self.assertEqual(rows[1]["book"],"fanduel")
        dk,books=merge_props(None,rows)
        self.assertEqual((len(dk["rows"]),len(books)),(1,1))
        item=dict(player="Jayson Tatum",team="BOS",market="Points + Rebounds + Assists",line=40.5,prices={"O":-115})
        dk,books=merge_props({"rows":[item],"quote":"2026-12-05T19:00:00Z","source":"https://example.com"},rows)
        self.assertEqual(len(dk["rows"]),1)
        self.assertEqual(dk["rows"][0]["prices"],{"O":-115})
        self.assertEqual(books[0]["book"],"fanduel")
        self.assertFalse(normalize_drop({"slate_date":"2026-12-04","rows":[row]},schedule,now))
        schedule["2026-12-05:BOS@DET"]["start"]="2026-12-05T19:30:00Z"
        self.assertFalse(normalize_drop({"slate_date":"2026-12-05","rows":[row]},schedule,now))

    def test_simulator_keeps_per_row_provenance_and_book(self):
        from slate_simulator import simulate_game
        r={"book":"draftkings","source":"https://thedropcoverage.com/api","quote":None,"seen":"2026-12-05T19:30:00Z",
           "team":"BOS","player":"Jayson Tatum","market":"Points","line":29.5,"prices":{"O":-110,"U":-110}}
        game={"id":"2026-12-05:BOS@DET","date":"2026-12-05","away":"BOS","home":"DET","lines":[],
              "props":{"quote":"2026-12-05T19:00:00Z","rows":[r]},"alternate_book_props":[{**r,"book":"fanduel","line":30.5}]}
        results=simulate_game(game,draws=300)["player_props"]
        self.assertEqual([(x["book"],x["line"],x["quote"]) for x in results],
                         [("draftkings",29.5,None),("fanduel",30.5,None)])
        self.assertIsNotNone(results[0]["p_over"])
        self.assertEqual(results[0]["seen"],r["seen"])
