import tempfile
import unittest
from pathlib import Path
from collect_quotes import stamp, capture, append_rows, exact_pairs

KINDS={"h2h":[{"name":"New England Patriots","price":-117},{"name":"Minnesota Vikings","price":101}],
       "spreads":[{"name":"New England Patriots","price":-110,"point":-1.5},{"name":"Minnesota Vikings","price":-110,"point":1.5}],
       "totals":[{"name":"Over","price":-107,"point":44},{"name":"Under","price":-113,"point":44}]}
def raw():
    return [dict(commence_time='2026-12-11T01:15:00Z',home_team='New England Patriots',away_team='Minnesota Vikings',
                 bookmakers=[dict(key=k,last_update='2026-12-11T01:10:00Z',
                   markets=[dict(key=m,outcomes=v) for m,v in KINDS.items()]) for k in ('draftkings','circasports','pinnacle')])]
def schedule():
    return [dict(id='2026_14_MIN_NE',away='MIN',home='NE',kickoff='2026-12-11T01:15:00Z',status='scheduled')]
class Capture(unittest.TestCase):
    def test_guard_uses_earlier_kickoff(self):
        r=capture(raw(),schedule(),stamp('2026-12-11T01:12:59Z'),'sha')
        self.assertEqual(len(r),12)
        self.assertFalse(any(x['is_official_close'] for x in r))
        self.assertFalse(capture(raw(),schedule(),stamp('2026-12-11T01:13:00Z'),'sha'))
        game=raw();game[0]['commence_time']='2026-12-11T01:14:00Z'
        self.assertFalse(capture(game,schedule(),stamp('2026-12-11T01:12:00Z'),'sha'))
    def test_no_repeated_polls_or_ambiguous_sides(self):
        seen=stamp('2026-12-11T01:11:00Z')
        r=capture(raw(),schedule(),seen,'one')
        s=capture(raw(),schedule(),stamp('2026-12-11T01:12:00Z'),'two')
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(append_rows(Path(d),r)['quote_sides_added'],12)
            self.assertEqual(append_rows(Path(d),s)['quote_sides_added'],0)
            z=raw();z[0]['bookmakers'][0]['last_update']='2026-12-11T01:11:30Z'
            latest=capture(z,schedule(),stamp('2026-12-11T01:12:00Z'),'three')
            self.assertEqual(append_rows(Path(d),latest)['quote_sides_added'],6)
        self.assertFalse(exact_pairs(r[:1]))
    def test_reject_future_and_unpaired_market(self):
        z=raw();z[0]['bookmakers'][0]['last_update']='2026-12-11T01:12:30Z'
        r=capture(z,schedule(),stamp('2026-12-11T01:12:00Z'),'s')
        self.assertEqual({x['book'] for x in r},{'circasports'})
        z=raw();z[0]['bookmakers'][0]['markets'][0]['outcomes']=KINDS['h2h'][:1]
        self.assertEqual(len(capture(z,schedule(),stamp('2026-12-11T01:12:00Z'),'s')),10)
