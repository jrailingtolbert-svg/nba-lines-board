import unittest
from prop_quote import annotate, prop_quote, parse_american, quote_identity


class PropQuoteTest(unittest.TestCase):
    def test_exact_pair(self):
        out=prop_quote({"O":"−120","U":"+110"})
        self.assertTrue(out["is_two_way"])
        self.assertAlmostEqual(out["no_vig"]["O"],(120/220)/(120/220+100/210))
        self.assertAlmostEqual(sum(out["no_vig"].values()),1)
        self.assertEqual(out["prices"],{"O":-120,"U":110})

    def test_one_way_and_invalid(self):
        over=prop_quote({"O":"+180","U":" "})
        self.assertFalse(over["is_two_way"])
        self.assertEqual(over["prices"],{"O":180})
        self.assertIsNone(over["no_vig"])
        self.assertAlmostEqual(over["raw_implied"]["O"],100/280)
        self.assertEqual(prop_quote({"O":False,"U":-100})["prices"],{"U":-100})
        self.assertEqual(prop_quote(None)["raw_implied"],{})
        for val in ("NaN","+12","foo",0,-99,100.5,True,float("inf"),10**1000):
            self.assertIsNone(parse_american(val))

    def test_does_not_add_snapshot_identity(self):
        row={"prices":{"O":180},"line":24.5}
        self.assertEqual(quote_identity(annotate(row)),row)

    def test_matching_threshold_does_not_fill_missing_side_from_a_second_snapshot(self):
        from public_snapshots import merge_props
        props={"source":"primary","quote":"2026-12-07T22:00Z",
               "rows":[dict(player="Player",team="CHI",market="Points",line=24.5,prices={"O":180})]}
        supplemental=[dict(book="draftkings",player="Player",team="CHI",market="Points",line=24.5,prices={"U":-190})]
        merged,_=merge_props(props,supplemental)
        self.assertEqual(merged["rows"][0]["prices"],{"O":180})
        self.assertIsNone(merged["rows"][0]["no_vig"])
