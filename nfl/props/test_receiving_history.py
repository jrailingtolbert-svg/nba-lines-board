import unittest
import numpy as np
import pandas as pd
from nfl_props import receiving_history_profile
class ReceivingHistoryTests(unittest.TestCase):
    def test_min_five_and_no_future_override_for_backtest(self):
        p={'A':pd.DataFrame({'receiving_yards':[6,0,64,0]})}
        self.assertIsNone(receiving_history_profile(p,'A',True,True))
        p['A'].loc[4]=12
        np.testing.assert_array_equal(receiving_history_profile(p,'A',True,True),[6,0,64,0,12])
        self.assertIsNone(receiving_history_profile(p,'A',True,False))
        self.assertIsNone(receiving_history_profile(p,'A',False,True))
        self.assertIsNone(receiving_history_profile(p,'B',True,True))
    def test_cap_and_reject_nonfinite(self):
        p={'A':pd.DataFrame({'receiving_yards':list(range(16))})}
        np.testing.assert_array_equal(receiving_history_profile(p,'A',True,True),list(range(4,16)))
        p['A'].loc[16]=np.nan
        self.assertIsNone(receiving_history_profile(p,'A',True,True))
