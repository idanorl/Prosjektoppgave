import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from kraftanalyse.germany_data import date_bounds, expected_grid, native_intervals, coverage, inspect_raw, SPEC
from kraftanalyse.intervals import parse_xml
from kraftanalyse.config import ROOT


class GermanyTests(unittest.TestCase):
    def test_raw_auction_validation_and_native_xml(self):
        xml = '''<Publication_MarketDocument><type>A44</type><TimeSeries>
        <businessType>A62</businessType><in_Domain.mRID>10Y1001A1001A82H</in_Domain.mRID>
        <currency_Unit.name>EUR</currency_Unit.name><price_Measure_Unit.name>MWH</price_Measure_Unit.name>
        <classificationSequence_AttributeInstanceComponent.position>1</classificationSequence_AttributeInstanceComponent.position>
        <curveType>A03</curveType><Period><timeInterval><start>2025-10-01T00:00Z</start>
        <end>2025-10-01T01:00Z</end></timeInterval><resolution>PT15M</resolution>
        <Point><position>1</position><price.amount>-3</price.amount></Point></Period></TimeSeries></Publication_MarketDocument>'''
        self.assertEqual(len(native_intervals(parse_xml(xml, SPEC))), 4)
        path = ROOT / "source.xml"
        with patch.object(Path, "read_text", return_value=xml):
            self.assertEqual(len(inspect_raw(path)), 1)
        with patch.object(Path, "read_text", return_value=xml.replace('position>1</classification', 'position>2</classification')):
            with self.assertRaises(ValueError):
                inspect_raw(path)

    def test_dynamic_boundary_excludes_today(self):
        start, end = date_bounds(pd.Timestamp("2026-10-15 14:00", tz="Europe/Berlin"))
        self.assertEqual(str(end), "2026-10-14 22:00:00+00:00")
        self.assertEqual(str(start), "2023-12-31 23:00:00+00:00")

    def test_transition_and_dst(self):
        for day, expected in [("2024-03-31", 23), ("2024-10-27", 25),
                              ("2025-09-30", 24), ("2025-10-01", 96),
                              ("2025-10-26", 100), ("2026-03-29", 92)]:
            start = pd.Timestamp(day, tz="Europe/Berlin")
            end = start + pd.DateOffset(days=1)
            self.assertEqual(len(expected_grid(start.tz_convert("UTC"), end.tz_convert("UTC"))), expected)

    def test_native_step_missing_and_duplicates(self):
        start = pd.Timestamp("2026-01-01", tz="UTC")
        frame = pd.DataFrame([dict(start=start, end=start+pd.Timedelta(hours=1), value=-5., resolution_s=900)])
        native = native_intervals(frame)
        self.assertEqual(len(native), 4)
        self.assertTrue(native.value.eq(-5).all())
        self.assertEqual(len(native_intervals(pd.concat([frame, frame]))), 4)
        _, missing = coverage(native.iloc[:3], start, start+pd.Timedelta(hours=1))
        self.assertEqual(len(missing), 1)
        conflict = pd.concat([frame, frame.assign(value=10)])
        with self.assertRaises(ValueError):
            native_intervals(conflict)


if __name__ == "__main__":
    unittest.main()
