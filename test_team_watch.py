from datetime import datetime
from unittest import TestCase

from team_watch import freeze_daily_watch, rank_watch, watch_day


def player(name, stats, gp=8):
    pts, reb, ast, stl, blk = stats
    return dict(name=name, gp=gp, pts=pts, reb=reb, ast=ast, stl=stl, blk=blk)


def time(value):
    return datetime.fromisoformat(value)


class TeamWatchTests(TestCase):
    def test_balanced_percentiles_beat_scoring_alone(self):
        sample = {"AAA": [player("Scorer", (40, 1, 1, 0, 0)), player("Balanced", (16, 8, 6, 2, 2))],
                  "BBB": [player("Other", (20, 5, 5, 1, 1)), player("Reserve", (12, 3, 2, 0, 0))]}
        out = rank_watch(sample)
        self.assertEqual([p["name"] for p in out["AAA"]], ["Balanced", "Scorer"])
        self.assertLess(out["AAA"][1]["watch_score"], out["AAA"][0]["watch_score"])

    def test_missing_stats_and_conflicting_duplicate_are_not_ranked(self):
        repeated = player("Good", (10, 4, 3, 1, 0))
        out = rank_watch({"AAA": [repeated, dict(repeated), player("Bad", (2, 6, 5, 1, 1)),
                                   player("Bad", (3, 6, 5, 1, 1)),
                                   player("Not measured", (50, 10, 10, None, 10)),
                                   player("Too few", (50, 10, 10, 10, 10), gp=4)],
                          "BBB": [player("Neighbor", (12, 2, 3, 1, 0))]})
        self.assertEqual([p["name"] for p in out["AAA"]], ["Good"])

    def test_ties_deterministic_and_limit_three(self):
        flat = (8, 3, 2, 1, 1)
        sample = {"AAA": [player("Y", flat), player("A", flat), player("Z", flat, gp=10),
                          player("F", flat), player("P", flat)], "BBB": [player("Neighbor", flat)]}
        out = rank_watch(sample)["AAA"]
        self.assertEqual([(p["name"], p["watch_score"]) for p in out], [("Z",50),("A",50),("F",50)])

    def test_boundary_and_first_complete_source_of_day(self):
        early = time("2026-12-07T11:59:59Z")
        boundary = time("2026-12-07T12:00:00Z")
        self.assertEqual(watch_day(early), "2026-12-06")
        self.assertEqual(watch_day(boundary), "2026-12-07")
        self.assertEqual(watch_day(time("2027-03-14T10:59:59Z")), "2027-03-13")
        self.assertEqual(watch_day(time("2027-03-14T11:00:00Z")), "2027-03-14")
        p = {"AAA": [player("One", (7, 2, 2, 1, 1))], "BBB": [player("Two", (8, 3, 2, 1, 1))]}
        old = freeze_daily_watch(None, p, early, p)
        self.assertIs(freeze_daily_watch(old, {"AAA":p["AAA"]}, boundary, p), old)
        new = freeze_daily_watch(old, p, boundary, p)
        self.assertEqual(new["date"], "2026-12-07")
        self.assertIs(freeze_daily_watch(new, p, time("2026-12-07T17:00:00Z"), p), new)
        self.assertIs(freeze_daily_watch(new, None, time("2026-12-08T17:00:00Z"), p), new)


    def test_cache_bootstrap_and_failed_next_period_preserves_watch(self):
        import json
        from team_stats import CLUBS, collect_team_data

        class MemoryPath:
            def __init__(self, data):
                self.text = json.dumps(data)
                self.parent = self
            def __truediv__(self, name):
                return self
            def read_text(self):
                return self.text
            def mkdir(self, **kwargs):
                pass
            def write_text(self, value):
                self.text = value

        asof = "2026-12-07T17:00:00Z"
        complete = {code:[player(code+" Starter", (13, 4, 2, 1, 0))] for code in CLUBS}
        data = {"season":2027, "stats_asof":asof, "schedule_attempt":asof, "score_attempt":asof,
                "player_attempt":asof, "players":complete, "available":list(CLUBS)}
        state = MemoryPath(data)
        def no_fetch(_):
            self.fail("A verifiably fresh complete cache should bootstrap without fetching")
        _, initial = collect_team_data({}, state, time("2026-12-07T17:10:00Z"), no_fetch)
        self.assertEqual(initial["teams"]["BOS"]["watch_date"], "2026-12-07")
        self.assertEqual(time(initial["teams"]["BOS"]["watch_asof"]), time(asof))
        self.assertEqual(initial["teams"]["BOS"]["watch"][0]["name"], "BOS Starter")

        next_day = "2026-12-08T12:01:00Z"
        saved = json.loads(state.text)
        saved["score_attempt"] = next_day
        saved["player_attempt"] = "2026-12-08T11:50:00Z"
        state.text = json.dumps(saved)
        calls = []
        def expired_fetch(url):
            calls.append(url)
            raise TimeoutError("test outage")
        _, unchanged = collect_team_data({}, state, time(next_day), expired_fetch)
        self.assertEqual(len(calls), 1, "Pull a new feed at rollover even when last try was 11 minutes ago")
        self.assertIn("byathlete", calls[0])
        self.assertEqual(unchanged["teams"]["BOS"]["watch"], initial["teams"]["BOS"]["watch"])
        self.assertEqual(unchanged["teams"]["BOS"]["watch_date"], "2026-12-07")
