import unittest
from pregame_guard import guarded, phase_ok

class PregameTests(unittest.TestCase):
    def test_phases(self):
        self.assertTrue(phase_ok({}, {"phase":"pre-match"}))
        self.assertFalse(phase_ok({"phase":"prematch"},{"phase":"in-play"}))
        self.assertFalse(phase_ok({"is_live":True}))
        self.assertFalse(phase_ok({"phase":None}))
    def test_time_and_trust(self):
        q="2026-12-08T00:20:00Z"; s="2026-12-08T00:24:00Z"; f="2026-12-08T00:25:00Z"
        tip="2026-12-08T00:30:00Z"
        self.assertTrue(guarded(q,s,f,tip,trusted_pregame=True))
        self.assertFalse(guarded(q,s,f,tip))
        self.assertFalse(guarded(q,s,f,tip,"2026-12-08T00:27:00Z",trusted_pregame=True))
        self.assertFalse(guarded(s,q,f,tip,trusted_pregame=True))
        self.assertFalse(guarded(q,s,tip,tip,trusted_pregame=True))
        self.assertFalse(guarded(None,s,f,tip,trusted_pregame=True))
