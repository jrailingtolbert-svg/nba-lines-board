from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

from capture_timed import collect_timed,schedule_actions,SLOTS,slot_path
from test_near_close_sources import EVENT,GAME,relay,props
from pregame_guard import dt

TIP=dt(GAME["start"])

class TimedCaptureTests(TestCase):
    def test_all_actual_tip_groups(self):
        base=dt("2026-12-29T00:30:00Z")
        schedule={}
        for i,(a,h,delta) in enumerate([("BOS","CLE",0),("NOP","TOR",30),("GSW","PHX",90),("MIN","DEN",180)]):
            tip=base+timedelta(minutes=delta)
            e="2026-12-28:"+a+"@"+h
            schedule[e]=dict(id=str(i),home=h,away=a,start=tip.isoformat(),state="pre",cancelled=False,final=False)
        with TemporaryDirectory() as td:
            actions,_=schedule_actions(Path(td),schedule,None,base-timedelta(minutes=65),timedelta(hours=5),set(),{})
        for e,g in schedule.items():
            tip=dt(g["start"])
            for slot,(start,end) in SLOTS.items():
                times=[at for at,records in actions.items() if (e,tip,slot) in records]
                self.assertEqual(min(times),tip-start+timedelta(seconds=5))
                self.assertTrue(all(tip-start<=x<tip-end for x in times))

    def run_capture(self, start, *, late=False, old=False, lost_props=False):
        time=[TIP-start];calls=[];published=[]
        def score(now):return {EVENT:dict(GAME)}
        def feed():
            calls.append(time[0])
            d=relay()
            for bk in d["bookmakers"]:
                for m in bk["markets"]:m["last_update"]=(time[0]-timedelta(seconds=3)).isoformat()
            return [d]
        def parse(html,url,seen):
            p=props()
            p["quote"]=(seen-timedelta(minutes=20)).isoformat()
            return EVENT,p
        def get_prop(url):
            if lost_props and time[0]>=TIP-timedelta(minutes=3):
                raise TimeoutError("late source unavailable")
            if late and time[0]>=TIP-timedelta(minutes=3):
                time[0]=TIP-timedelta(minutes=1,seconds=59)
            return "html"
        with TemporaryDirectory() as td, patch("capture_timed.parse_props",side_effect=parse):
            state=Path(td)
            arch=["near_close/2026-12-07/BKN@CHI.json"] if old else []
            collect_timed(state,timedelta(hours=2),clock=lambda:time[0],
                          pause=lambda x:time.__setitem__(0,time[0]+timedelta(seconds=x)),
                          fetch_score=score,fetch_relay=feed,
                          prop_paths=lambda *x:{EVENT:["https://moonshotparlays.com/props/nba/test-game/"]},
                          fetch_prop=get_prop,archived_paths=arch,
                          publish=lambda paths:published.append([p.name for p in paths]))
            files={p.name:json.loads(p.read_text()) for p in state.rglob("*.json")}
        return files,calls,published

    def test_targets_and_legacy_reuse(self):
        files,calls,published=self.run_capture(timedelta(minutes=65))
        for slot in SLOTS:
            x=files["BKN@CHI-"+slot+".json"]
            self.assertEqual(x["milestone"],slot)
            self.assertEqual(x["props_status"],"paired_observation")
            self.assertEqual(len(x["draftkings_props"]["rows"]),1)
            self.assertIsNone(x["draftkings_props"]["quote_time_utc"])
            self.assertTrue(x["draftkings_props"]["source_snapshot_older_than_15m"])
            self.assertGreaterEqual(x["prop_minutes_before_tip"],SLOTS[slot][1].total_seconds()/60)
        self.assertEqual(files["BKN@CHI.json"]["capture_window"],"T3_T2")
        self.assertEqual(len(files["BKN@CHI.json"]["draftkings_props"]["rows"]),2)
        self.assertEqual(len(calls),len(set(calls))) # no duplicated same-time polls
        self.assertIn(["BKN@CHI-T60.json"],published)
        self.assertIn(["BKN@CHI-T15.json"],published)

    def test_late_prop_miss_retains_legacy(self):
        files,_,_=self.run_capture(timedelta(minutes=16),lost_props=True)
        self.assertIn("BKN@CHI-T60.missed.json",files)
        self.assertEqual(files["BKN@CHI-T3.json"]["props_status"],"COLLECTOR_FAILED")
        self.assertIsNone(files["BKN@CHI-T3.json"]["draftkings_props"])
        self.assertEqual(files["BKN@CHI.json"]["capture_window"],"T15_T2_poll")
        self.assertIsNotNone(files["BKN@CHI.json"]["draftkings_props"])

    def test_late_snapshot_never_admitted(self):
        files,_,_=self.run_capture(timedelta(minutes=16),late=True)
        # The concurrent game relay may finish before or after the deliberately
        # late prop request. Both safe dispositions must reject late prop rows.
        if "BKN@CHI-T3.json" in files:
            self.assertEqual(files["BKN@CHI-T3.json"]["props_status"],"LATE_SNAPSHOT")
            self.assertIsNone(files["BKN@CHI-T3.json"]["draftkings_props"])
        else:
            self.assertEqual(files["BKN@CHI-T3.missed.json"]["reason"],"LATE_SNAPSHOT")
        self.assertEqual(files["BKN@CHI.json"]["capture_window"],"T15_T2_poll")

    def test_existing_legacy_does_not_block_named_slots(self):
        files,_,_=self.run_capture(timedelta(minutes=16),old=True)
        self.assertNotIn("BKN@CHI.json",files)
        self.assertIn("BKN@CHI-T15.json",files)
        self.assertIn("BKN@CHI-T3.json",files)
