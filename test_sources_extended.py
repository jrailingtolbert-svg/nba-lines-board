import unittest
from datetime import date,datetime,timezone
from book_extension import parse_event
from player_history import collect,for_game
class SourcesTest(unittest.TestCase):
 def test_extended_provenance(self):
    t="2026-12-05T19:00:00Z"
    event=dict(bookmakers=[dict(key="draftkings",markets=[
      dict(key="alternate_spreads",last_update=t,outcomes=[dict(name="Detroit Pistons",point=3.5,price=-110)]),
      dict(key="player_points_alternate",last_update=t,outcomes=[dict(description="Jayson Tatum",name="Over",point=35.5,price=220)])])])
    g,p=parse_event(event,"2026-12-06T00:30:00Z",datetime(2026,12,5,20,tzinfo=timezone.utc),{"jaysontatum":"BOS"})
    self.assertEqual(g[0]["market"],"alternate_spreads")
    self.assertEqual((p[0]["team"],p[0]["variant"],p[0]["prices"]),("BOS","alternate",{"O":220}))
 def test_player_history_keeps_pretip_only(self):
    def get(table,y,cols):
      if table=="player_seasons":return [dict(player_id="p",name="A Name")]
      if table=="team_seasons":return [dict(team_id="t",nba_abbrev="BOS")]
      base={k:0 for k in cols}
      return [{**base,"team_id":"t","player_id":"p","game_id":gid,"game_date":day,"min":10,"pts":5}
        for gid,day in [("0021",date(2026,12,4)),("0022",date(2026,12,5)),("0013",date(2026,12,3))]]
    h,stat=collect(date(2026,12,5),get)
    self.assertEqual(stat["eligible"],1)
    self.assertEqual(for_game(h,date(2026,12,5),{"BOS"})["BOS"]["aname"][0]["PTS"],5)
