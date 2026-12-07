import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from capture_dk_close import collect
from pregame_guard import dt

TIP = "2026-12-08T01:00Z"
class TargetedCloseTests(TestCase):
    def test_only_near_pregame_targets_trigger_relay(self):
        e={"id":"1","date":TIP,"status":{"type":{"state":"pre"}},"competitions":[{"competitors":[
           {"homeAway":"home","team":{"displayName":"Chicago Bulls"}},
           {"homeAway":"away","team":{"displayName":"Brooklyn Nets"}}]}]}
        calls=[]
        scoreboard=lambda _: json.dumps({"events":[e]})
        def mock_relay(path, targets, now, archive, clock):
            self.assertEqual(list(targets),["2026-12-07:BKN@CHI"])
            self.assertNotEqual(path,state)
            calls.append(now)
        with TemporaryDirectory() as d:
            state=Path(d)
            self.assertEqual(collect(state,clock=lambda:dt("2026-12-08T00:53Z"),scoreboard=scoreboard,relay=mock_relay),1)
            self.assertEqual(collect(state,clock=lambda:dt("2026-12-08T00:58Z"),scoreboard=scoreboard,relay=mock_relay),0)
            self.assertEqual(collect(state,clock=lambda:dt("2026-12-08T00:30Z"),scoreboard=scoreboard,relay=mock_relay),0)
        self.assertEqual(len(calls),1)
