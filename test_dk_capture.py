from datetime import datetime
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from book_extension import parse_event
from build_site import add_public_lines, archive_dk_props
from dk_capture import finalized, record_total
from pregame_guard import dt

KEY = "2026-12-07:BKN@CHI"
TIP = "2026-12-08T01:00:00Z"
MORNING = "2026-12-07T14:55:00Z"
NEAR = "2026-12-08T00:57:30Z"
SCHEDULE = {KEY:dict(home="CHI",away="BKN",state="pre",cancelled=False,start=TIP)}

def paired(line):
    return [dict(name="Over",point=line,price=-110),dict(name="Under",point=line,price=-110)]

def event(markets):
    return dict(sport_key="basketball_nba",home_team="Chicago Bulls",away_team="Brooklyn Nets",
                commence_time=TIP,bookmakers=[dict(key="draftkings",last_update=MORNING,markets=markets)])

def prop(key, lines):
    return dict(key=key,last_update=MORNING,outcomes=[
        dict(x,description="Player Example") for line in lines for x in paired(line)])

class CaptureTests(unittest.TestCase):
    def test_main_vs_alternate_and_ambiguous(self):
        game=event([prop("player_points",[20.5]),prop("player_points_alternate",[20.5,25.5]),
                    prop("player_rebounds",[4.5,5.5])])
        _, rows=parse_event(game,TIP,dt(MORNING),{})
        self.assertEqual([r["is_main_line"] for r in rows],[True,False,False,None,None])
        self.assertTrue(all(r["quote_time_utc"]==MORNING for r in rows))
        self.assertTrue(all(r["observed_at_utc"]==MORNING for r in rows))

    def test_relay_history_and_close(self):
        with TemporaryDirectory() as td:
            arch={}
            def collect(observed, quote, number, **extras):
                e=event([dict(key="totals",last_update=quote,outcomes=paired(number),**extras)])
                with patch("build_site.github_json",return_value=[e]):
                    add_public_lines(Path(td),SCHEDULE,dt(MORNING),arch,lambda:dt(observed))
            collect(MORNING,"2026-12-07T14:52:00Z",220.5)
            collect("2026-12-07T15:55:00Z","2026-12-07T15:52:00Z",222.5)
            collect("2026-12-08T00:50:00Z","2026-12-08T00:49:00Z",221.5)
            collect(NEAR,"2026-12-08T00:49:00Z",221.5) # Same quote; new observation
            collect("2026-12-08T00:58:00Z","2026-12-08T00:57:00Z",227.5)
            collect("2026-12-08T00:57:40Z","2026-12-08T00:57:00Z",229.5,phase="live")
            out=finalized(arch,SCHEDULE,dt(TIP))[KEY]
            self.assertEqual(out["first_morning"]["line"],220.5)
            self.assertFalse(out["first_morning"]["is_opener"])
            self.assertTrue(out["near_close"]["is_closer"])
            self.assertEqual(out["near_close"]["observed_at_utc"],NEAR)
            self.assertEqual(out["near_close"]["line"],221.5)
            self.assertEqual(out["last_pregame"]["line"],221.5)
            self.assertFalse(finalized(arch,SCHEDULE,dt(NEAR))[KEY]["near_close"]["is_closer"])
            moved={KEY:dict(SCHEDULE[KEY],start="2026-12-08T00:57:00Z")}
            self.assertFalse(finalized(arch,moved,dt(TIP))[KEY]["near_close"]["is_closer"])
            delayed={KEY:dict(SCHEDULE[KEY],start="2026-12-08T01:25:00Z")}
            self.assertEqual(finalized(arch,delayed,dt("2026-12-08T01:25:00Z"))[KEY]["near_close_status"],"missed")

    def test_stale_or_book_level_is_not_near_close(self):
        arch={}
        game=event([dict(key="totals",last_update="2026-12-08T00:00:00Z",outcomes=paired(229.5))])
        lines,_=parse_event(game,TIP,dt(NEAR))
        record_total(arch,KEY,lines[0],dt(NEAR),TIP)
        self.assertNotIn("near_close",arch[KEY])
        game["bookmakers"][0]["markets"][0].pop("last_update")
        lines,_=parse_event(game,TIP,dt(NEAR))
        fresh={}
        record_total(fresh,KEY,lines[0],dt(NEAR),TIP)
        self.assertEqual(fresh,{})

    def test_unverified_publisher_props_do_not_become_main(self):
        with TemporaryDirectory() as td:
            state=Path(td)/"state"
            web=Path(td)/"site"
            props={KEY:dict(quote=MORNING,seen=MORNING,source="https://moonshotparlays.com/props/nba/test/",
                            rows=[dict(player="Example",market="Points",line=22.5,
                                       prices={"O":-110,"U":-110},is_main_line=True)])}
            for _ in range(2):
                archive_dk_props(state,web,props,SCHEDULE,dt(MORNING),{KEY})
            out=json.loads((web/"prop-history/2026-12-07.json").read_text())[KEY]
            self.assertEqual(len(out),1)
            row=out[0]["rows"][0]
            self.assertIsNone(row["is_main_line"])
            self.assertIsNone(row["quote_time_utc"])
            self.assertEqual(row["source_snapshot_at_utc"],MORNING)
            self.assertEqual(row["observed_at_utc"],MORNING)
