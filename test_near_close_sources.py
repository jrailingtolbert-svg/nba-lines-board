import copy
import unittest

from near_close_sources import capture_event, match_relay, trusted_tip
from pregame_guard import dt

EVENT = "2026-12-07:BKN@CHI"
GAME = dict(home="CHI", away="BKN", start="2026-12-08T01:00:00Z",
            id="123", state="pre", cancelled=False)
SEEN = "2026-12-08T00:57:30Z"
QUOTE = "2026-12-08T00:56:20Z"


def outcomes(*specs):
    return [dict(name=name, price=price, **({"point": point} if point is not None else {}))
            for name, price, point in specs]


def markets():
    return [
        dict(key="h2h", last_update=QUOTE, outcomes=outcomes(
            ("Brooklyn Nets", 130, None), ("Chicago Bulls", -145, None))),
        dict(key="spreads", last_update=QUOTE, outcomes=outcomes(
            ("Brooklyn Nets", -110, 2.5), ("Chicago Bulls", -109, -2.5))),
        dict(key="totals", last_update=QUOTE, outcomes=outcomes(
            ("Over", -108, 222.5), ("Under", -112, 222.5))),
    ]


def relay():
    return dict(sport_key="basketball_nba", home_team="Chicago Bulls",
                away_team="Brooklyn Nets", commence_time="2026-12-08T01:12:00Z",
                bookmakers=[dict(key=k, last_update=QUOTE, markets=markets())
                            for k in ("draftkings", "circasports", "lowvigag", "other")])


def props():
    return dict(event=EVENT, source="https://moonshotparlays.com/props/nba/test-game/",
                tip="2026-12-08T01:00:00Z", quote="2026-12-08T00:35:00Z", rows=[
        dict(team="CHI", player="Sample Player", market="Points", line=19.5, prices={"O": 115}),
        dict(team="CHI", player="Sample Player", market="Assists", line=3.5,
             prices={"O": -110, "U": -112}),
        dict(team="TOR", player="Wrong Club", market="Points", line=17.5, prices={"O": -110}),
    ])


class NearCloseSourceTests(unittest.TestCase):
    def test_matchup_date_and_scope(self):
        row = relay()
        self.assertEqual(match_relay({EVENT: GAME}, [row]), {EVENT: row})
        self.assertEqual(match_relay({EVENT: GAME}, [row, row]), {})
        self.assertEqual(match_relay({EVENT: GAME}, [dict(row, commence_time="2026-12-09T01:00Z")]), {})
        self.assertEqual(match_relay({EVENT: GAME}, [dict(row, away_team="Miami Heat")]), {})
        self.assertEqual(match_relay({EVENT: dict(GAME, state="in")}, [row]), {})
        self.assertIsNone(trusted_tip(EVENT, dict(GAME, cancelled=True), row))
        self.assertEqual(trusted_tip(EVENT, GAME, row), dt(GAME["start"]))
        early = dict(row, commence_time="2026-12-08T00:59Z")
        self.assertEqual(trusted_tip(EVENT, GAME, early), dt("2026-12-08T00:59Z"))

    def test_cutoff_uses_earliest_start_and_timing(self):
        row = relay()
        self.assertIsNone(capture_event(EVENT, GAME, row, "2026-12-08T00:56:59Z"))
        self.assertIsNone(capture_event(EVENT, GAME, row, "2026-12-08T00:58Z"))
        self.assertIsNone(capture_event(EVENT, GAME, row, "2026-12-08T00:57:10"))
        self.assertIsNone(capture_event(EVENT, GAME, row, SEEN, scheduled_tip="2026-12-08T00:59Z"))
        report = capture_event(EVENT, GAME, row, "2026-12-08T00:57Z")
        self.assertEqual(report["status"], "captured")
        self.assertFalse(report["official_close"])
        self.assertEqual(report["cutoff_utc"], "2026-12-08T00:58:00Z")
        self.assertEqual(report["relay_tip_utc"], "2026-12-08T01:12:00Z")

    def test_books_separate_with_exact_market_and_valid_sources(self):
        row = relay()
        row["bookmakers"][0]["markets"][0]["last_update"] = "2026-12-08T00:40Z"
        row["bookmakers"][0]["markets"][1]["outcomes"][1]["point"] = -1.5
        row["bookmakers"][1]["markets"][0].pop("last_update")
        row["bookmakers"][2]["markets"][0]["is_live"] = True
        report = capture_event(EVENT, GAME, row, SEEN)
        by_book = report["game_markets"]
        self.assertEqual(set(by_book), {"circasports", "draftkings", "lowvig"})
        self.assertEqual([r["market"] for r in by_book["draftkings"]], ["totals"])
        self.assertEqual([r["market"] for r in by_book["circasports"]], ["spreads", "totals"])
        self.assertEqual([r["market"] for r in by_book["lowvig"]], ["spreads", "totals"])
        self.assertEqual(by_book["draftkings"][0]["quote_time_utc"], QUOTE)
        self.assertEqual(by_book["draftkings"][0]["quote_age_seconds"], 70)

    def test_prop_capture_only_and_independent_clock(self):
        row, p = relay(), props()
        report = capture_event(EVENT, GAME, row, SEEN, prop=p, prop_seen="2026-12-08T00:57:32Z")
        data = report["draftkings_props"]
        self.assertTrue(data["capture_only"])
        self.assertIsNone(data["quote_time_utc"])
        self.assertTrue(data["source_snapshot_older_than_15m"])
        self.assertEqual(data["source_snapshot_at_utc"], p["quote"])
        self.assertEqual(len(data["rows"]), 2)
        self.assertEqual(data["rows"][0]["prices"], {"O": 115})
        self.assertIsNone(data["rows"][0]["no_vig"])
        self.assertIsNone(capture_event(EVENT, GAME, row, SEEN, prop=p, prop_seen="2026-12-08T00:58Z")["draftkings_props"])
        p["event"] = "2026-12-07:TOR@CHI"
        self.assertIsNone(capture_event(EVENT, GAME, row, SEEN, prop=p, prop_seen=SEEN)["draftkings_props"])

    def test_conflicting_prop_offers_never_form_pair(self):
        p = props()
        r = copy.deepcopy(p["rows"][0])
        r["prices"] = {"U": -120}
        p["rows"].append(r)
        report = capture_event(EVENT, GAME, relay(), SEEN, prop=p, prop_seen=SEEN)
        self.assertEqual([r["market"] for r in report["draftkings_props"]["rows"]], ["Assists"])
