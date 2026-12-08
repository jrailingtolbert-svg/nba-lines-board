from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from capture_near_close import collect


EVENT = "2026-12-07:BKN@CHI"
TIP = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)


class SchedulerTests(TestCase):
    def go(self, until, *, dry=False, closed=False, lost=False, poll=False, late_lost=False, archived=False):
        at = [TIP - until]
        calls = []
        score = dict(id="1", home="CHI", away="BKN", start=TIP.isoformat(),
                     state="pre", cancelled=False, final=False)

        def scores(_):
            if closed and at[0] >= TIP - timedelta(minutes=3):
                return {EVENT: dict(score, state="in")}
            return {EVENT: score}

        def feed():
            calls.append(at[0])
            if (lost and len(calls) == 2) or (late_lost and len(calls) > 2):
                raise TimeoutError("mock relay")
            return [dict(sport_key="basketball_nba", home_team="Chicago Bulls",
                         away_team="Brooklyn Nets", commence_time=TIP.isoformat(),
                         bookmakers=[dict(key="draftkings", markets=[
                             dict(key="h2h", last_update=(at[0] - timedelta(seconds=5)).isoformat(),
                                  outcomes=[dict(name="Chicago Bulls", price=-110),
                                            dict(name="Brooklyn Nets", price=-110)])])])]
        with TemporaryDirectory() as tmp:
            state = Path(tmp)
            count = collect(state, timedelta(minutes=18), clock=lambda: at[0],
                            pause=lambda seconds: at.__setitem__(0, at[0]+timedelta(seconds=seconds)),
                            fetch_score=scores, fetch_relay=feed, prop_paths=lambda *args: {},
                            dry_run=dry, poll_window=poll,
                            archived_paths=["near_close/2026-12-07/BKN@CHI.json"] if archived else ())
            files = list(state.rglob("*.json"))
            return count, [json.loads(f.read_text()) for f in files], calls

    def test_waits_until_exact_window(self):
        count, rows, calls = self.go(timedelta(minutes=13))
        self.assertEqual(count, 1)
        self.assertEqual(calls[1], TIP - timedelta(minutes=2, seconds=55))
        self.assertEqual(rows[0]["event"], EVENT)
        self.assertFalse(rows[0]["official_close"])
        self.assertIn("draftkings", rows[0]["game_markets"])
        self.assertIsNone(rows[0]["draftkings_props"])

    def test_retry_inside_window(self):
        count, rows, calls = self.go(timedelta(minutes=5), lost=True)
        self.assertEqual(count, 1)
        self.assertEqual(calls[-1], TIP - timedelta(minutes=2, seconds=26))

    def test_never_backfills_or_writes_on_preview(self):
        self.assertEqual(self.go(timedelta(minutes=2)), (0, [], []))
        count, rows, calls = self.go(timedelta(minutes=8), dry=True)
        self.assertEqual((count, rows, len(calls)), (0, [], 1))

    def test_live_status_at_fetch_prevents_capture(self):
        count, rows, _ = self.go(timedelta(minutes=8), closed=True)
        self.assertEqual((count, rows), (0, []))

    def test_poll_preserves_early_quote_when_late_requests_fail(self):
        count, rows, calls = self.go(timedelta(minutes=11), poll=True, late_lost=True)
        self.assertEqual(count, 1)
        self.assertEqual(calls[1], TIP - timedelta(minutes=11))
        self.assertEqual(rows[0]["capture_window"], "T15_T2_poll")
        self.assertEqual(datetime.fromisoformat(rows[0]["game_observed_at_utc"]), calls[1])

    def test_poll_prefers_strict_and_never_backfills(self):
        count, rows, calls = self.go(timedelta(minutes=11), poll=True)
        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["capture_window"], "T3_T2")
        self.assertEqual(datetime.fromisoformat(rows[0]["game_observed_at_utc"]), calls[-1])
        self.assertEqual(self.go(timedelta(minutes=2), poll=True), (0, [], []))
        self.assertEqual(self.go(timedelta(minutes=8), poll=True, archived=True), (0, [], []))
