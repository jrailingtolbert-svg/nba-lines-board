import unittest
from datetime import datetime, timezone

from nba_injuries import INDEX, PDF, fetch_injury_report, injuries_for_game, parse_report

PDF_LAYOUT = """Injury Report: 12/05/26 03:15 PM

Game Date    Game Time    Matchup   Team                           Player Name          Current Status   Reason
                                                                                                         Injury/Illness - Right Knee
12/05/2026   07:30 (ET)   BOS@DET   Detroit Pistons                Cunningham, Cade     Out
                                                                                                         Tendinopathy
                                                                   Duren, Jalen         Out              Injury/Illness - Right Hamstring
                                                                                                         Strain, Left Ankle Sprain

                                    Portland Trail Blazers                                              NOT YET SUBMITTED
             10:00 (ET)   MEM@POR   Memphis Grizzlies              Boozer, Cameron      Out              Coach's decision
                                    Portland Trail Blazers         Holiday, Jrue        Questionable     Injury/Illness - Left Shoulder

                                                             Page 1 of 3
\f                                         Injury Report: 12/05/26 03:15 PM
                                                                Williams III, Robert   Questionable   Gastrointestinal Illness

12/06/2026   03:30 (ET)   PHX@HOU   Phoenix Suns                                                      NOT YET SUBMITTED

                                    Houston Rockets                                                   NOT YET SUBMITTED

\f                            Injury Report: 12/05/26 03:15 PM
             WAS@NYK   Washington Wizards                      NOT YET SUBMITTED

                       New York Knicks                         NOT YET SUBMITTED
"""

NOW = datetime(2026, 12, 5, 20, 20, tzinfo=timezone.utc)


class Tests(unittest.TestCase):
    def test_report_context_continues_over_page_break(self):
        stamp, games = parse_report(PDF_LAYOUT)
        self.assertEqual(stamp.astimezone(timezone.utc).isoformat(), "2026-12-05T20:15:00+00:00")
        self.assertEqual(games["2026-12-05:BOS@DET"]["DET"]["players"][0],
          {"player": "Cade Cunningham", "status": "Out", "reason": "Injury/Illness - Right Knee Tendinopathy"})
        self.assertIn("Left Ankle Sprain", games["2026-12-05:BOS@DET"]["DET"]["players"][1]["reason"])
        self.assertEqual(games["2026-12-05:MEM@POR"]["POR"]["players"][1]["player"], "Robert Williams III")
        self.assertEqual(games["2026-12-06:PHX@HOU"]["HOU"]["status"], "not_submitted")
        self.assertIn("2026-12-06:WAS@NYK", games)

    def test_loader_ignores_yesterday_and_future_snapshot(self):
        today = PDF+"Injury-Report_2026-12-05_03_15PM.pdf"
        urls = [PDF+"Injury-Report_2026-12-05_03_30PM.pdf",today,PDF+"Injury-Report_2026-12-04_11_45PM.pdf"]
        calls = []
        def loader(url):
            calls.append(url)
            return " ".join(urls).encode() if url.startswith(INDEX) else PDF_LAYOUT.encode()
        report = fetch_injury_report(NOW, loader, bytes.decode)
        self.assertEqual(report["source"], today)
        self.assertEqual(calls, [INDEX+"?hidenav=true",today])
        bos = injuries_for_game(report, "2026-12-05:BOS@DET", "BOS", "DET")
        self.assertEqual(bos["teams"]["BOS"]["status"], "not_listed")
        absent = injuries_for_game(report, "2026-12-06:BOS@DET", "BOS", "DET")
        self.assertEqual(absent["teams"]["DET"]["status"], "not_listed")

    def test_bad_report_fails_closed(self):
        self.assertEqual(fetch_injury_report(NOW, lambda _: b"404")["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
