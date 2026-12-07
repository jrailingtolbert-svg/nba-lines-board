from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json

from challenger_props import choose, distribution, publish, settle

DAY=date(2026,12,7)
NOW=datetime.fromisoformat("2026-12-07T18:00:00+00:00")
EVENT="2026-12-07:MIA@IND"
TIP="2026-12-08T00:00:00Z"
OFFER={"player":"Test Player","team":"MIA","market":"Pts + Reb + Ast","line":24.5,"prices":{"O":-120,"U":105}}
SOURCE="https://moonshotparlays.com/props/nba/test/"


def fixture(rows=None):
    g=dict(id="123",start=TIP,home="IND",away="MIA",state="pre",cancelled=False)
    q=dict(tip=TIP,source=SOURCE,seen="2026-12-07T17:30Z",quote="2026-12-07T17:25Z",rows=rows or [OFFER])
    h={("MIA","testplayer"):[(date(2026,12,d),dict(MIN=30,PTS=20,REB=5,AST=4)) for d in (1,2,3,4)]}
    return {EVENT:g},{EVENT:q},h


class ChallengerPropsTests(TestCase):
    def test_exact_pregame_market_no_minimum_edge_and_one_pick(self):
        games,offers,h=fixture([{**OFFER,"prices":{"O":-999,"U":-999}}, {**OFFER,"line":25.5,"prices":{"O":-999}}])
        out,skip=choose(games,games,offers,{EVENT},h,NOW)
        self.assertEqual(len(out),1)
        pick=next(iter(out.values()))
        self.assertFalse(pick["real_wager"])
        self.assertEqual(pick["market"],"PROP:Pts + Rebs + Asts")
        self.assertLess(pick["estimated_units"],0)
        self.assertEqual((pick["side"],pick["line"],pick["price"]),("over",24.5,-999))
        self.assertEqual(pick["sample"]["games"],4)
        self.assertEqual(choose(games,games,offers,set(),h,NOW)[0],{})

    def test_inplay_future_and_conflicting_price_excluded(self):
        g,q,h=fixture([OFFER,{**OFFER,"prices":{"O":130,"U":-115}}])
        self.assertFalse(choose(g,g,q,{EVENT},h,NOW)[0])
        for fields in (dict(quote="2026-12-07T19:00Z"),dict(quote="2026-12-07T08:00Z"),dict(phase="in-play")):
            g,q,h=fixture();q[EVENT].update(fields)
            self.assertFalse(choose(g,g,q,{EVENT},h,NOW)[0])

    def test_known_out_dropped_but_unknown_report_not_a_block(self):
        g,q,h=fixture()
        g[EVENT]["injuries"]=dict(source="https://ak-static.cms.nba.com/referee/injury/Injury-Report_x.pdf",
             published_at="2026-12-07T17:00Z",teams={"MIA":{"status":"submitted","players":[{"player":"Test Player","status":"Out"}]}})
        self.assertFalse(choose(g,g,q,{EVENT},h,NOW)[0])
        g[EVENT]["injuries"]["published_at"]="2026-12-07T19:00Z"
        self.assertIn("injury_report",next(iter(choose(g,g,q,{EVENT},h,NOW)[0].values()))["coverage_gaps"])

    def test_push_and_lookahead_for_individual_and_combo(self):
        _,_,h=fixture()
        rows=h[("MIA","testplayer")]+[(DAY,dict(MIN=36,PTS=100,REB=10,AST=10))]
        d=distribution(rows,"Pts + Rebs + Asts",29,DAY)
        self.assertEqual((d["p_over"],d["p_under"],d["games"],d["observed_high"]),(.5,.5,4,29))
        self.assertGreater(d["p_push"],0)
        self.assertEqual(distribution(rows,"Pts + Rebs + Asts",28.5,DAY)["p_push"],0)

    def test_archive_preserves_price_and_grades_verified_final(self):
        g,q,h=fixture()
        with TemporaryDirectory() as tmp:
            state,web=Path(tmp)/"state",Path(tmp)/"web"
            def run(t=NOW):
                return publish(state,web,games=g,official=g,offers=q,seen_this_run={EVENT},history=h,through="2026-12-06",now=t,enable_new=True)
            self.assertEqual(run()[0]["new_picks"],1)
            q[EVENT]["rows"]=[{**OFFER,"prices":{"O":150,"U":-180}}]
            self.assertEqual(run()[0]["new_picks"],0)
            g[EVENT].update(state="post",final=True)
            next_day=datetime.fromisoformat("2026-12-08T10:00Z")
            self.assertEqual(run(next_day)[1][0]["result"],"PENDING")
            h[("MIA","testplayer")].append((DAY,dict(MIN=33,PTS=20,REB=5,AST=4)))
            metrics,picks=run(next_day)
            self.assertEqual((picks[0]["result"],picks[0]["price"],picks[0]["actual"]),("W",-120,29))
            self.assertEqual(metrics["brier_by_market"]["Pts + Rebs + Asts"]["n"],1)
            self.assertEqual(json.loads((web/"challenger-props"/"2026-12-07.json").read_text())["picks"],picks)

    def test_default_is_paused_and_keeps_existing_rows(self):
        g,q,h=fixture()
        with TemporaryDirectory() as tmp:
            paths=Path(tmp)/"state",Path(tmp)/"web"
            args=dict(games=g,official=g,offers=q,seen_this_run={EVENT},history=h,through="2026-12-06",now=NOW)
            self.assertEqual(publish(*paths,**args)[0]["new_picks"],0)
            self.assertEqual(publish(*paths,**args,enable_new=True)[0]["new_picks"],1)
            status,picks=publish(*paths,**args)
            self.assertFalse(status["new_picks_enabled"])
            self.assertEqual(status["new_picks"],0)
            self.assertEqual(len(picks),1)
