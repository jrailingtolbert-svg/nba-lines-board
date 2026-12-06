from datetime import date
import unittest
import role_inputs as r


def row(gid, d, h, a, **kw):
    return dict(game_id=gid, game_date=date.fromisoformat(d), game_type="regular_season",
                home_team_id=h, away_team_id=a, **kw)


GAME1 = row("g1", "2026-12-04", "1", "2")
GAME2 = row("g2", "2026-12-05", "1", "2")
GAME3 = row("g3", "2026-12-06", "2", "1")
GAME4 = row("g4", "2026-12-07", "1", "2")
FIXTURES = {
    "team_seasons": [dict(team_id=str(i), is_nba=True, nba_abbrev=n)
                    for i, n in enumerate(("BOS", "DET", "MEM"), 1)],
    "player_seasons": [{"player_id": "p1", "name": "Jóse Example"},
                       {"player_id": "p2", "name": "Casey Bench"}],
    "games": [GAME1, GAME2, GAME3],
    "schedule": [
        dict(GAME1, start_time="2026-12-05T00:00Z", status="final"),
        dict(GAME2, start_time="2026-12-06T00:00Z", status="final",
             label="Emirates NBA Cup", sub_label="East Quarterfinal"),
        dict(GAME3, start_time="2026-12-06T18:00Z", status="scheduled"),
        dict(GAME4, start_time="2026-12-07T22:00Z", status="scheduled")],
}
FIXTURES["team_game_logs"] = [dict(game_id=g["game_id"], game_date=g["game_date"],
                                  team_id=t, opp_team_id=o, min=48, pts=120-i, poss=96)
                             for g in FIXTURES["games"]
                             for i, (t, o) in enumerate((("1", "2"), ("2", "1")))]
FIXTURES["player_game_logs"] = [
    dict(game_id="g1", game_date=GAME1["game_date"], team_id="1", opp_team_id="2",
         player_id="p1", min=34, pts=19, fga=15, fta=0, pf=2),
    dict(game_id="g2", game_date=GAME2["game_date"], team_id="1", opp_team_id="2",
         player_id="p1", min=39, pts=31, fga=20, fta=5),
    dict(game_id="g2", game_date=GAME2["game_date"], team_id="2", opp_team_id="1",
         player_id="p2", min=13, pts=5, fga=7, fta=None),
    dict(game_id="g3", game_date=GAME3["game_date"], team_id="1", opp_team_id="2",
         player_id="p1", min=10, pts=80, fga=44, fta=0),
]


class TestRoleInputs(unittest.TestCase):
    def setUp(self):
        self.ctx = r.collect("2026-12-06", lambda k, year, cols: FIXTURES[k])

    def test_no_same_day_or_future_labels(self):
        g = r.for_game(self.ctx, "2026-12-05", home="BOS", away="DET")
        self.assertEqual(g["cup_stage"], "quarterfinal")
        self.assertTrue(g["schedule_verified"])
        self.assertEqual(g["game_id"], "g2")
        self.assertEqual(g["teams"]["BOS"]["games"][0]["points"], 120)
        self.assertEqual(g["teams"]["BOS"]["games"][0]["opp_points"], 119)
        self.assertEqual(g["teams"]["BOS"]["games"][0]["possessions"], 96)
        self.assertEqual(g["teams"]["BOS"]["games"][0]["cup_stage"], "non_cup")
        self.assertEqual(g["teams"]["BOS"]["players"]["joseexample"][0]["FTA"], 0)
        self.assertEqual([x["PTS"] for x in g["teams"]["BOS"]["players"]["joseexample"]], [19])
        self.assertFalse(g["teams"]["DET"]["players"])  # No target-date Casey stats
        self.assertEqual(r.actual_result(self.ctx, "g2")["home_pts"], 120)
        self.assertIsNone(r.actual_result(self.ctx, "g3"))
        self.assertEqual(self.ctx["coverage"], {"2027:team_game_logs": 4, "2027:player_game_logs": 3})

    def test_rest_and_missing_fields_not_zeroed(self):
        g = r.for_game(self.ctx, "2026-12-06", home="DET", away="BOS")
        self.assertTrue(g["teams"]["BOS"]["back_to_back"])
        self.assertEqual(g["teams"]["BOS"]["rest_days"], 0)
        self.assertEqual(g["teams"]["BOS"]["rest_hours"], 18)
        self.assertIsNone(g["cup_stage"])
        self.assertNotIn("FTA", g["teams"]["DET"]["players"]["caseybench"][0])
        self.assertEqual(r.for_game(self.ctx, "2026-12-07", home="BOS", away="DET")["teams"]["BOS"]
                         ["rest_quality"], "scheduled_previous_game")

    def test_only_roster_snapshot_known_before_tip_and_as_of(self):
        snap = {"timestamp": "2026-12-06T12:00Z", "team": {"abbreviation": "DET"}, "season": {"year": 2027},
                "athletes": [dict(id="x", displayName="José Example", position={"abbreviation": "G"})] +
                            [dict(id=str(i),displayName=f"Player no Box {i}") for i in range(7)]}
        kwargs = dict(home="DET", away="BOS", roster_snapshots={"DET": snap})
        g = r.for_game(self.ctx, "2026-12-06", as_of="2026-12-06T13:00Z", **kwargs)
        det = g["teams"]["DET"]
        self.assertEqual(det["roster_quality"], "timestamped_espn_roster")
        self.assertNotIn("caseybench", det["roster"])
        self.assertEqual(det["roster"]["joseexample"]["player_id"], "p1")
        self.assertEqual(det["prior_team_players"]["joseexample"][-1]["PTS"], 31)
        g = r.for_game(self.ctx, "2026-12-06", as_of="2026-12-06T11:00Z", **kwargs)
        self.assertEqual(g["teams"]["DET"]["recent_roster"], ["caseybench"])
        snap["timestamp"] = "2026-12-06T19:00Z"
        g = r.for_game(self.ctx, "2026-12-06", as_of="2026-12-06T20:00Z", **kwargs)
        self.assertEqual(g["teams"]["DET"]["recent_roster"], ["caseybench"])

    def test_unverified_schedule_and_source_gap(self):
        def fail(k, y, cols):
            if k == "schedule":
                raise OSError("missing")
            return FIXTURES[k]
        c = r.collect("2026-12-06", fail)
        g = r.for_game(c, "2026-12-05", home="BOS", away="DET")
        self.assertFalse(g["schedule_verified"])
        self.assertIsNone(g["cup_stage"])
        self.assertIn("2027:schedule", g["errors"])
        self.assertEqual(g["teams"]["BOS"]["rest_days"], 0)


if __name__ == "__main__":
    unittest.main()
