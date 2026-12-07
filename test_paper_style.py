from datetime import date
import unittest
from paper_style import complete_boxes, style_before


class ShotProfileTests(unittest.TestCase):
    def test_score_reconciliation_and_cutoff(self):
        team = {"PTS":100,"FGM":38,"FGA":88,"3PM":12,"3PA":36,"FTA":17,"TO":11}
        rival = {"PTS":92,"FGM":35,"FGA":80,"3PM":9,"3PA":30,"FTA":15,"TO":14}
        dates = [f"2026-12-0{i}" for i in range(1, 6)]
        games = [{"date":d,"home":"MIA","away":"IND","hp":100,"ap":92} for d in dates]
        boxes = {(d,c):nums.copy() for d in dates for c,nums in [("MIA",team),("IND",rival)]}
        boxes[(dates[1],"IND")]["PTS"] = 99
        self.assertEqual(style_before(dates[3], ["MIA"], games, boxes), {})  # only two reconciled before cutoff
        stats = style_before(dates[4], ["MIA"], games, boxes)["MIA"]
        self.assertEqual(stats["own"], {"games":3,"efg":50.0,"three_rate":40.9,"ft_rate":19.3,"tov":11.0,"fg_misses":50.0})
        self.assertEqual(stats["allowed"]["efg"],49.4)
        self.assertEqual(stats["through"],dates[3])

    def test_full_box_and_duplicate_player(self):
        d = date(2026,12,5)
        row = {"MIN":48,"PTS":20,"FGM":7,"FGA":17,"3PM":2,"3PA":5,"FTA":4,"TO":2}
        data = {("MIA",str(i)):[(d,row.copy())] for i in range(5)}
        self.assertEqual(complete_boxes(data)[(d.isoformat(),"MIA")]["PTS"],100)
        data[("MIA","4")].append((d,row))
        self.assertEqual(complete_boxes(data),{})


if __name__ == "__main__":
    unittest.main()
