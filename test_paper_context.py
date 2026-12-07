from datetime import date
from unittest import TestCase

from paper_context import build_paper_context


def game(day, away, home, ap, hp, neutral=False):
    return {"date": day, "away": away, "home": home, "ap": ap, "hp": hp, "neutral": neutral}


class PaperContextTests(TestCase):
    EVENT = "2026-12-07:BKN@CHI"

    def build(self, verified=(), **kwargs):
        return build_paper_context({self.EVENT: {"away": "BKN", "home": "CHI"}}, verified, **kwargs)[self.EVENT]

    def test_strict_cutoffs_form_venue_and_prior_h2h_only(self):
        raw = [game("2026-12-04","BKN","BOS",110,102),
               game("2026-12-05","CHI","MEM",106,105,True),
               game("2026-12-06","BKN","CHI",113,119),
               game("2026-12-07","BKN","CHI",150,100),
               game("2026-12-08","BKN","IND",170,100)]
        older = [game("2026-01-18","CHI","BKN",90,110)]
        context = self.build(raw, prior_h2h=older)
        s = context["snapshots"]
        self.assertEqual([x["before_date"] for x in s], ["2026-12-07","2026-12-06","2026-12-05"])
        self.assertEqual(s[0]["teams"]["BKN"]["last5"]["ppg"],111.5)
        self.assertEqual(s[0]["teams"]["CHI"]["last5"]["n"],2)
        self.assertEqual(s[0]["teams"]["CHI"]["venue"]["n"],1)
        self.assertEqual(s[0]["h2h"]["n"],2)
        self.assertEqual(s[0]["h2h"]["home_avg_margin"],-7)
        self.assertEqual(s[1]["h2h"]["n"],1)
        self.assertEqual(s[1]["teams"]["BKN"]["last5"]["n"],1)
        self.assertEqual(s[2]["teams"]["CHI"]["last5"]["n"],0)

    def test_player_roles_cut_dates_and_only_verified_opponents(self):
        raw = [game("2026-12-04","CHI","BKN",100,109),
               game("2026-12-05","BKN","BOS",110,102)]
        boxes = {("BKN","Some Player"): [(date(2026,12,3),{"MIN":11,"PTS":3,"player_name":"Some Player"}),
                 (date(2026,12,4),{"MIN":20,"PTS":14,"REB":7,"player_name":"Some Player"}),
                 (date(2026,12,5),{"MIN":30,"PTS":22,"player_name":"Some Player"}),
                 (date(2026,12,5),{"MIN":30,"PTS":23,"player_name":"Some Player"}),
                 (date(2026,12,6),{"MIN":0,"PTS":0}),
                 (date(2026,12,7),{"MIN":34,"PTS":25})]}
        x = self.build(raw, player_history=boxes)["snapshots"][0]["players"]["BKN"]["someplayer"]
        self.assertEqual(x["recent"]["n"],2)  # Conflict, DNP, and same-day row all excluded.
        self.assertEqual(x["versus"]["pts"],14)
        self.assertEqual(x["versus"]["n"],1)
        self.assertEqual(x["recent"]["stat_n"]["reb"],1)
        self.assertIsNone(x["recent"]["ast"])

    def test_injuries_verified_timestamp_and_matchup_names_only(self):
        known = {"status":"available", "published_at":"2026-12-07T15:00Z", "checked_at":"2026-12-07T15:01Z",
                 "source":"https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-07.pdf",
                 "teams": {"BKN":{"status":"submitted","players":[{"player":"A Player","status":"Out","reason":"Ankle"}]},
                           "CHI":{"status":"not_submitted","players":[]},
                           "BOS":{"status":"confirmed_clear","players":[]}}}
        invalid = [{**known,"source":"https://example.com/report.pdf"},
                   {**known,"published_at":"2026-12-07T15:02Z"},
                   {**known,"published_at":"2026-12-08T12:00Z","checked_at":"2026-12-08T12:01Z"}]
        x = self.build(injury_games={self.EVENT:[known,known,*invalid]})["injuries"]
        self.assertEqual(len(x),1)
        self.assertEqual(x[0]["published_at"],"2026-12-07T15:00:00+00:00")
        self.assertEqual(x[0]["teams"]["BKN"]["players"][0]["name"],"A Player")
        self.assertEqual(x[0]["teams"]["CHI"]["status"],"not_submitted")
        self.assertNotIn("BOS",x[0]["teams"])

    def test_unknown_venue_is_not_counted_and_cancelled_not_rendered(self):
        raw = [game("2026-12-04","BKN","BOS",110,102,None)]
        v = self.build(raw)["snapshots"][0]["teams"]["BKN"]["venue"]
        self.assertEqual((v["n"],v["unknown_venue"]),(0,1))
        records = build_paper_context({self.EVENT: {"away":"BKN","home":"CHI","cancelled":True}}, raw)
        self.assertNotIn(self.EVENT, records)
