import unittest
import pandas as pd
from kraftanalyse.germany_no2_weekly_plots import weekly


class WeeklyTests(unittest.TestCase):
    def test_mixed_resolution_weighting_and_missing_week(self):
        start=pd.Timestamp('2024-01-01',tz='Europe/Berlin')
        end=start+pd.DateOffset(days=14)
        boundary=start+pd.DateOffset(days=7)
        data=pd.DataFrame([dict(start=start,end=start+pd.Timedelta('15min'),value=100),
                           dict(start=start+pd.Timedelta('15min'),end=boundary,value=20)])
        result=weekly(data,start,end)
        self.assertAlmostEqual(result.weekly_price.iloc[0],(100*.25+20*167.75)/168)
        self.assertTrue(pd.isna(result.weekly_price.iloc[1]))
        self.assertEqual(result.covered_hours.iloc[1],0)

    def test_dst_and_cross_week_flagged_interval(self):
        start=pd.Timestamp('2024-03-25',tz='Europe/Berlin')
        end=start+pd.DateOffset(days=14)
        data=pd.DataFrame([dict(start=start,end=end,value=7,quality_flag='review_product_boundaries')])
        result=weekly(data,start,end)
        self.assertEqual(result.expected_hours.tolist(),[167,168])
        self.assertEqual(result.weekly_price.tolist(),[7,7])
        self.assertEqual(result.flagged_source_intervals.tolist(),[1,1])


if __name__=='__main__':
    unittest.main()
