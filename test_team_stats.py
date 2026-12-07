import unittest
from datetime import datetime

import team_stats as ts


def event(day, ident, home, away, hp, ap, neutral=False, typ=2, cup=False):
    e = {"id": ident, "date": day+"T23:00Z", "name": "Matchup",
         "season": {"year": 2027, "type": typ}, "competitions": [{
            "neutralSite": neutral, "status": {"type": {"state": "post", "completed": True}},
            "type": {"id": "39", "abbreviation": "CC"} if cup else {"abbreviation": "STD"},
            "notes": [{"headline": "NBA Cup Championship"}] if cup else [],
            "competitors": [{"homeAway": "home", "score": {"value":hp}, "team":{"abbreviation":home}},
                            {"homeAway": "away", "score": str(ap), "team":{"abbreviation":away}}]}]}
    return e


class TestTeamStats(unittest.TestCase):
    def test_explicit_season_cup_final_and_scores(self):
        v = ts._game(event("2026-10-20","1","BOS","NY",109,102),2027)
        self.assertEqual((v["home"],v["away"],v["hp"],v["ap"]),("BOS","NYK",109,102))
        for kwargs in ({"typ":1},{"typ":3},{"cup":True}):
            self.assertIsNone(ts._game(event("2026-10-20","1","BOS","NY",109,102,**kwargs),2027))
        self.assertIsNone(ts._game(event("2026-10-20","1","BOS","NY",102,102),2027))
        self.assertIsNone(ts._game(event("2026-10-20","1","BOS","NY",102,0),2027))

    def test_pregame_scope_home_away_neutral(self):
        games = [
            ts._game(event("2026-10-20","1","BOS","NY",109,102),2027),
            ts._game(event("2026-10-21","2","NY","BOS",109,102,neutral=True),2027),
            ts._game(event("2026-10-22","3","CHI","BOS",101,105),2027),
            ts._game(event("2026-10-23","4","NY","BOS",109,101),2027),
        ]
        key="2026-10-22:BOS@CHI"
        s={key:{"away":"BOS","home":"CHI","neutral_site":True}}
        out=ts.matchup_records(s,games,{"BOS","NYK","CHI"})[key]
        self.assertEqual(out["away"]["season"],{"w":1,"l":1})
        self.assertEqual(out["away"]["last5"],{"w":1,"l":1})
        self.assertEqual(out["away"]["home"],{"w":1,"l":0})
        self.assertEqual(out["away"]["away"],{"w":0,"l":0})
        self.assertTrue(out["neutral_site"])

    def test_unknown_venue_does_not_invent_split(self):
        gs=[ts._game(event("2026-10-20","1","BOS","NY",109,102,neutral=None),2027)]
        key="2026-10-21:NYK@BOS"
        o=ts.matchup_records({key:{"away":"NYK","home":"BOS"}},gs,{"BOS"})[key]
        self.assertIsNone(o["away"])
        self.assertIsNone(o["home"]["home"])
        self.assertEqual(o["home"]["season"]["w"],1)

    def test_player_fields_aligned_by_name(self):
        names=list(reversed(ts.FIELDS.values()))
        n=names.index("fieldGoalPct")
        vals=[2]*len(names)
        vals[n]=45.156
        p={"requestedSeason":{"year":2027,"type":{"id":"2"}},"pagination":{"pages":1},
           "categories":[{"name":"all","names":names}],
           "athletes":[{"athlete":{"id":"1","displayName":"Sample","teamShortName":"GS","teams":[{},{}]},
                        "categories":[{"name":"all","values":vals}]}]}
        x=ts.parse_players(p,2027)["GSW"][0]
        self.assertEqual((x["gp"],x["fg_pct"],x["multi_team"]),(2,45.2,True))
        p["requestedSeason"]["year"]=2026
        with self.assertRaises(ValueError): ts.parse_players(p,2027)

    def test_espn_portrait_requires_matching_provider_athlete_id(self):
        player = {"id": "3945274", "headshot": {"href": "https://a.espncdn.com/i/headshots/nba/players/full/3945274.png"}}
        self.assertEqual(ts.verified_headshot_id(player), "3945274")
        for href in ("https://evil.test/3945274.png",
                     "https://a.espncdn.com/i/headshots/nba/players/full/1.png",
                     "https://a.espncdn.com/i/headshots/nba/players/full/3945274.png?redirect=x"):
            self.assertIsNone(ts.verified_headshot_id({**player, "headshot": {"href": href}}))
        self.assertIsNone(ts.verified_headshot_id({"id": "3945274"}))

    def test_offline_fixture_does_not_write_or_present_zeroes(self):
        class ReadOnlyState:
            def __truediv__(self, name):
                return self
            def read_text(self):
                raise FileNotFoundError()
            def write_text(self, _):
                raise AssertionError("Unexpected write")
        key="2026-10-21:NYK@BOS"
        rows,data=ts.collect_team_data({key:{"away":"NYK","home":"BOS"}},ReadOnlyState(),
                                      datetime.fromisoformat("2026-12-07T18:00Z"),fetch=None)
        self.assertEqual(len(data["teams"]),30)
        self.assertIsNone(rows[key]["away"])
        self.assertEqual(data["teams"]["BOS"]["stats_status"],"unavailable")
