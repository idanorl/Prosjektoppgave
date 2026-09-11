"""Små syntetiske datasett tester metodefeil, uten API eller produksjonsdata."""
import unittest

import numpy as np
import pandas as pd

from kraftanalyse.intervals import aggregate, clean_intervals, parse_xml


class IntervalTests(unittest.TestCase):
    def setUp(self):
        self.start = pd.Timestamp("2026-01-01", tz="UTC")
        self.end = self.start + pd.Timedelta(hours=1)

    def frame(self, values):
        starts = pd.date_range(self.start, periods=len(values), freq="15min")
        return clean_intervals(pd.DataFrame({"start": starts, "end": starts+pd.Timedelta(minutes=15), "value": values}))

    def test_power_and_energy_have_different_aggregation(self):
        frame = self.frame([10, 20, 30, 40])
        self.assertEqual(aggregate(frame, self.start, self.end).iloc[0], 25)
        self.assertEqual(aggregate(frame, self.start, self.end, kind="sum").iloc[0], 100)

    def test_missing_quarter_is_not_zero_or_interpolated(self):
        result = aggregate(self.frame([10, np.nan, 30, 40]), self.start, self.end)
        self.assertTrue(pd.isna(result.iloc[0]))

    def test_do_not_invent_quarter_hour_observations(self):
        frame = pd.DataFrame({"start": [self.start], "end": [self.end], "value": [100]})
        self.assertTrue(aggregate(frame, self.start, self.end, "15min").isna().all())

    def test_conflicting_duplicate_rejected(self):
        frame = self.frame([10, 20, 30, 40])
        other = frame.iloc[[0]].copy()
        other["value"] = 999
        with self.assertRaises(ValueError):
            clean_intervals(pd.concat([frame, other]))

    def test_xml_a03_is_explicit_step_not_missing_data(self):
        xml = '''<Document><TimeSeries><quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name>
        <curveType>A03</curveType><Period><timeInterval><start>2026-01-01T00:00Z</start>
        <end>2026-01-01T01:00Z</end></timeInterval><resolution>PT15M</resolution>
        <Point><position>1</position><quantity>10</quantity></Point>
        <Point><position>3</position><quantity>30</quantity></Point></Period></TimeSeries></Document>'''
        spec = dict(method="query_load", kwargs={}, unit="MW", column="load")
        frame = parse_xml(xml, spec)
        self.assertEqual(aggregate(frame, self.start, self.end).iloc[0], 20)
        self.assertEqual(aggregate(frame, self.start, self.end, "15min").tolist(), [10, 10, 30, 30])
        spec["unit"] = "MWh"
        with self.assertRaises(ValueError):
            parse_xml(xml, spec)

    def test_dst_keeps_23_and_25_hours(self):
        for day, expected in [("2026-03-29", 23), ("2025-10-26", 25)]:
            start = pd.Timestamp(day, tz="Europe/Oslo")
            end = start + pd.DateOffset(days=1)
            index = pd.date_range(start.tz_convert("UTC"), end.tz_convert("UTC"), freq="h", inclusive="left")
            self.assertEqual(len(index), expected)
            self.assertFalse(index.duplicated().any())


if __name__ == "__main__":
    unittest.main()
