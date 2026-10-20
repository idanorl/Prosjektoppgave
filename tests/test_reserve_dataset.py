"""Checks for data-only collection: elapsed days, DST and independent coverage."""
import unittest
import pandas as pd

from kraftanalyse.reserve_dataset import date_bounds, quality_table


class CollectionTests(unittest.TestCase):
    def test_current_day_is_excluded_and_history_is_capped(self):
        start, end = date_bounds(2026, pd.Timestamp("2026-10-15 12:00", tz="Europe/Oslo"))
        self.assertEqual(str(start), "2025-12-31 23:00:00+00:00")
        self.assertEqual(str(end), "2026-10-14 22:00:00+00:00")
        _, old_end = date_bounds(2025, pd.Timestamp("2026-10-15", tz="UTC"))
        self.assertEqual(str(old_end), "2025-12-31 23:00:00+00:00")
        with self.assertRaises(ValueError):
            date_bounds(2027, pd.Timestamp("2026-10-15", tz="UTC"))

    def test_last_complete_day_does_not_fill_or_truncate_other_series(self):
        index = pd.date_range("2026-03-28", "2026-03-31", tz="Europe/Oslo", freq="h", inclusive="left").tz_convert("UTC")
        self.assertEqual(len(index), 71)
        table = pd.DataFrame({"mfrr_up_price_eur_mw": 0., "mfrr_up_volume_mw": 5.}, index=index)
        table.loc[index[-24:], "mfrr_up_price_eur_mw"] = float("nan")
        original = table.copy()
        qa = quality_table(table, {"mfrr": [3600]}).set_index("variable")
        self.assertEqual(qa.loc["mfrr_up_price_eur_mw", "latest_complete_local_date"], "2026-03-29")
        self.assertEqual(qa.loc["mfrr_up_volume_mw", "latest_complete_local_date"], "2026-03-30")
        self.assertEqual(qa.loc["mfrr_up_price_eur_mw", "missing"], 24)
        self.assertEqual(qa.loc["mfrr_up_price_eur_mw", "minimum"], 0)
        pd.testing.assert_frame_equal(table, original)

    def test_empty_variable_does_not_report_complete_day(self):
        index = pd.date_range("2026-01-01", periods=24, freq="h", tz="UTC")
        frame = pd.DataFrame({"mfrr_down_volume_mw": float("nan")}, index=index)
        qa = quality_table(frame, {}).iloc[0]
        self.assertEqual(qa.observations, 0)
        self.assertEqual(qa.coverage_pct, 0)
        self.assertIsNone(qa.latest_complete_local_date)


if __name__ == "__main__":
    unittest.main()
