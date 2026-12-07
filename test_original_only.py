import unittest
from original_only import challenger_report, slate, SIMULATION


class PublicEngineAllowlistTests(unittest.TestCase):
    def test_filters_forecasts_and_non_original_paper(self):
        original={"model":"Challenger v0.1","lines":[]}
        paper={"model":"Challenger v0.1 / open paper v2","real_wager":False,"price":-110}
        v={"games":[original,{"model":"Injury Shadow"},{"model":"V5"}],
           "props":[{"model":"Prop Lab"}],"paper":[paper,dict(paper,model="AI Paper")]}
        self.assertEqual(challenger_report(v),{"games":[original],"paper":[paper]})

    def test_old_snapshots_only_keep_original_simulation(self):
        core={"version":SIMULATION,"score":{"home":105,"away":109},"game_lines":[{"p_win":.4}],
              "player_props":[{"p_over":.5}],"role_scenarios":{"cases":[{"test":1}]},
              "notes":["Old experimental note"]}
        out=slate({"real":core,"experiment":dict(core,version="alternate engine")})
        self.assertEqual(list(out),["real"])
        self.assertNotIn("role_scenarios",out["real"])
        self.assertNotIn("Old experimental note",out["real"]["notes"])
        self.assertEqual(out["real"]["player_props"],core["player_props"])
