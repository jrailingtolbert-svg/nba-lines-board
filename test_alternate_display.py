import unittest
from datetime import datetime, timezone
from alternate_display import public_day


class AlternateDisplayTests(unittest.TestCase):
    def test_only_public_fields_and_prior_tip(self):
        d="2026-12-07"
        now=datetime(2026,12,7,16,tzinfo=timezone.utc)
        g=dict(asof="2026-12-07T15:00Z",tipoff_utc="2026-12-08T01:00Z")
        r=dict(player="Example",team="CHI",market="PTS",side="under",line=22.5,p=.625)
        g["rows"]=[dict(**r,raw_model=1,player_id="hidden"),dict(r,team="LAL"),dict(r,line=22)]
        value=dict(date=d,unverified=True,version="v0.2-frozen-22647",games={
            d+":BKN@CHI":g,
            d+":BOS@NYK":dict(g,asof="2026-12-08T00:55Z"),
        })
        output=public_day(value,d,now)
        self.assertEqual(list(output["games"]),[d+":BKN@CHI"])
        self.assertEqual(output["games"][d+":BKN@CHI"]["rows"],[r])
        self.assertIsNone(public_day(dict(value,unverified=False),d,now))
