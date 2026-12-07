from datetime import date,datetime
from unittest import TestCase
from challenger_prop_settlement import confirmed_dnp
from challenger_props import settle


def fixture():
    g=dict(id="1234",home="IND",away="MIA",state="post",final=True,
           start="2026-12-08T00:00Z",hp=100,ap=100)
    def played(t,i):
        return dict(athlete=dict(id=f"{t}{i}",displayName=f"{t} reserve {i}"),
                    stats=["48", "20", "2","2","0","0","0","0"])
    def team(t):
        return dict(team={"abbreviation":t},statistics=[dict(
            labels=["MIN","PTS","REB","AST","STL","BLK","TO","PF"],
            athletes=[played(t,i) for i in range(5)])])
    final=[dict(homeAway=t,team={"abbreviation":g[t]},score=100) for t in ("home","away")]
    doc=dict(header={"competitions":[dict(id="1234",status={"type":{"state":"post","completed":True}},competitors=final)]},
             boxscore={"players":[team(t) for t in ("MIA","IND")]})
    return g,doc


class ChallengerPropDnpTests(TestCase):
    def test_explicit_and_zero_minutes_need_verified_final_and_no_participation(self):
        g,doc=fixture()
        r=doc["boxscore"]["players"][0]["statistics"][0]["athletes"]
        r.extend([dict(athlete={"id":"72","displayName":"True DNP"},didNotPlay=True),
                  dict(athlete={"id":"73","displayName":"Clock Zero"},stats=["0:00",*["0"]*7]),
                  dict(athlete={"id":"74","displayName":"Rounded Zero"},stats=["0",*["0"]*7])])
        doc["plays"]=[{"participants":[{"athlete":{"id":"MIA0"}}]}]
        evidence=confirmed_dnp(doc,g)
        self.assertEqual(set(evidence),{("MIA","truednp"),("MIA","clockzero")})
        doc["plays"][0]["participants"].append({"athlete":{"id":"73"}})
        self.assertNotIn(("MIA","clockzero"),confirmed_dnp(doc,g))
        self.assertEqual(confirmed_dnp(doc,{**g,"final":False}),{})
        self.assertEqual(confirmed_dnp(doc,{**g,"id":"555"}),{})

    def test_ambiguous_absence_does_not_void_without_confirmed_out(self):
        g,doc=fixture()
        report=dict(source="https://ak-static.cms.nba.com/referee/injury/Injury-Report_test.pdf",
                    published_at="2026-12-07T23:00Z",checked_at="2026-12-07T23:01Z",
                    teams={"MIA":{"status":"submitted","players":[{"player":"Late Out","status":"Out"}]}})
        self.assertEqual(confirmed_dnp(doc,g),{})
        proof=confirmed_dnp(doc,g,[report])
        self.assertIn(("MIA","lateout"),proof)
        self.assertFalse(confirmed_dnp(doc,g,[{**report,"published_at":"2026-12-08T00:00Z","checked_at":"2026-12-08T00:01Z"}]))
        self.assertFalse(confirmed_dnp(doc,g,[report,{**report,"published_at":"2026-12-07T23:20Z","checked_at":"2026-12-07T23:21Z","teams":{"MIA":{"status":"submitted","players":[{"player":"Late Out","status":"Available"}]}}}]))

    def test_void_counts_zero_units_no_fake_actual_and_positive_box_takes_priority(self):
        day=date(2026,12,7)
        now=datetime.fromisoformat("2026-12-08T02:00Z")
        event="2026-12-07:MIA@IND"
        p=dict(event=event,team="MIA",player="Test Player",market="PROP:Points",side="over",
               line=10.5,price=-110,result="UNMATCHED",units=None,actual=None)
        ev={(event,"MIA","testplayer"):{"kind":"final_box_dnp","box":"verified"}}
        official={event:{"state":"post","final":True}}
        row=settle(p,official,{},"2026-12-06",now,ev)
        self.assertEqual((row["result"],row["units"],row["actual"]),("VOID",0,None))
        played={("MIA","testplayer"):[(day,{"MIN":25,"PTS":22})]}
        self.assertEqual(settle(p,official,played,day.isoformat(),now,ev)["result"],"W")
