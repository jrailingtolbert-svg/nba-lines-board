import unittest
from datetime import date
from archive_odds import collect_archive
class ArchivedOddsTests(unittest.TestCase):
 def test_labels_and_pre_tip_separation(self):
    def reader(ns,table,season,cols):
       if table=="team_seasons":return ([dict(team_id="a",nba_abbrev="BOS"),dict(team_id="h",nba_abbrev="DET")],None)
       if table=="games":return ([dict(game_id=k,game_date=d,home_team_id="h",away_team_id="a") for k,d in
                                   [("x",date(2026,12,4)),("y",date(2026,12,5)),("z",date(2026,12,3))]],None)
       baseline={k:-110 for k in cols};baseline.update(game_id="x",home_team_id="h",away_team_id="a",open_spread=5.5,close_spread=4.5,open_total=206.5,close_total=207.5)
       return ([dict(baseline,provider_id="100"),dict(baseline,provider_id="100",game_id="y"),dict(baseline,provider_id="sbr",game_id="z")],"2026-12-05T19:00:00Z")
    by,m=collect_archive(date(2026,12,5),reader)
    self.assertEqual(m["count"],1)
    self.assertEqual(list(by),["2026-12-04:BOS@DET"])
    rows=by["2026-12-04:BOS@DET"]
    self.assertEqual(len(rows),6)
    p=next(x for x in rows if x["market"]=="spreads" and x["stage"]=="close")
    self.assertEqual([v["line"] for v in p["sides"]],[4.5,-4.5])
