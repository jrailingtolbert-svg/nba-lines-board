from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from paper_publish import publish_paper_context

class PaperPublishTests(TestCase):
    def test_public_packet_covers_picks_and_archives_after_tip(self):
        def load(p): return json.loads(p.read_text())
        def write(p,x): p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x))
        with TemporaryDirectory() as temp:
            root=Path(temp); state=root/"state"; web=root/"out"
            e="2026-12-07:MIA@IND";g=dict(home="IND",away="MIA",state="pre",start="2026-12-08T00:00:00Z")
            verified=dict(g0=dict(date="2026-12-06",home="IND",away="MIA",hp=115,ap=110,neutral=False))
            write(state/"team_stats_cache.json",{"season":2027,"games":verified})
            write(root/"paper-h2h-prior.json",{"season":2026,"games":[dict(date="2026-03-29",home="IND",away="MIA",hp=135,ap=118)]})
            write(root/"ai-paper"/"2026-12-07.json",{"date":"2026-12-07","picks":[dict(event=e,real_wager=False)]})
            inp=dict(games={e:g},schedule={e:g},injuries={},player_history={})
            now=datetime.fromisoformat("2026-12-07T19:00:00+00:00")
            self.assertEqual(publish_paper_context(root,state,web,now=now,**inp)["refreshed"],1)
            archive=web/"paper-context"/"2026-12-07.json"
            row=load(archive)["games"][e]; s=row["snapshots"][0]
            self.assertEqual(s["h2h"]["n"],2)
            self.assertEqual(s["teams"]["MIA"]["last5"]["ppg"],110)
            self.assertEqual(s["rest"]["MIA"]["days_off"],0)
            self.assertEqual(row["snapshots"][1]["rest"],{})
            old=archive.read_text()
            g["state"]="post";verified["g1"]=dict(date="2026-12-07",home="IND",away="MIA",hp=144,ap=90)
            write(state/"team_stats_cache.json",{"season":2027,"games":verified})
            later=datetime.fromisoformat("2026-12-08T05:00:00+00:00")
            self.assertEqual(publish_paper_context(root,state,web,now=later,**inp)["refreshed"],0)
            self.assertEqual(archive.read_text(),old)
