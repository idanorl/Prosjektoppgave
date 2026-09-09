"""Små syntetiske datasett tester metodefeil, uten API eller produksjonsdata."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

from kraftanalyse.analysis import baseline_models, model_scenario_summary
from kraftanalyse.config import load_config, ROOT
from kraftanalyse.external import aware_dates, read_reserve, read_reservoir
from kraftanalyse.features import build_features, fit_thresholds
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


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(ROOT / "configs" / "no2.json")

    def test_errors_and_partial_flow_sign(self):
        df = pd.DataFrame({"load_actual_MW": [110], "load_forecast_MW": [100],
                           "wind_actual_MW": [20], "wind_forecast_MW": [30],
                           "flow_NO_2_DK_1_MW": [50], "flow_DK_1_NO_2_MW": [10]},
                          index=pd.date_range("2026-01-01", periods=1, tz="UTC"))
        result = build_features(df, self.cfg)
        self.assertEqual(result.load_error_MW.iloc[0], 10)
        self.assertEqual(result.wind_error_MW.iloc[0], -10)
        self.assertEqual(result.net_load_error_onshore_MW.iloc[0], 20)
        self.assertEqual(result.net_import_DK_1_MW.iloc[0], -40)
        self.assertNotIn("net_import_MW", result)

    def test_thresholds_do_not_see_test_period(self):
        index = pd.date_range("2026-01-01", periods=100, freq="h", tz="UTC")
        df = pd.DataFrame({"load_forecast_MW": np.arange(100.)}, index=index)
        before = fit_thresholds(df, index[70])
        df.loc[index[70]:, "load_forecast_MW"] = 1e9
        self.assertEqual(before, fit_thresholds(df, index[70]))

    def test_baseline_parameters_do_not_see_test_targets(self):
        index = pd.date_range("2026-01-01", periods=300, freq="h", tz="UTC")
        x = np.arange(300.)
        df = pd.DataFrame({"load_forecast_MW": x, "reserve_target": 2*x+5}, index=index)
        first = baseline_models(df, index[210])[2]
        df.loc[index[210]:, "reserve_target"] = 1e9
        second = baseline_models(df, index[210])[2]
        pd.testing.assert_frame_equal(first, second)

    def test_external_rejects_naive_dates(self):
        with self.assertRaises(ValueError):
            aware_dates(pd.Series(["2026-01-01 00:00"]))

    def test_reserve_energy_is_sum_and_mixed_product_rejected(self):
        cfg = self.cfg | {"start_ts": pd.Timestamp("2026-01-01", tz="UTC"), "end_ts": pd.Timestamp("2026-01-01T01:00Z")}
        starts = pd.date_range(cfg["start_ts"], periods=4, freq="15min")
        frame = pd.DataFrame({"start": starts, "end": starts+pd.Timedelta(minutes=15),
                              "area": "NO_2", "product": "mFRR", "stage": "activation", "direction": "up",
                              "metric": "energy", "unit": "MWh", "value": [1, 2, 3, 4], "source": "SYNTHETIC TEST"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reserve.csv"
            frame.to_csv(path, index=False)
            series, _ = read_reserve(path, cfg, "1h")
            self.assertEqual(series.iloc[0], 10)
            frame.loc[0, "product"] = "aFRR"
            frame.to_csv(path, index=False)
            with self.assertRaises(ValueError):
                read_reserve(path, cfg, "1h")

    def test_reservoir_waits_for_publication_and_has_no_false_normal(self):
        frame = pd.DataFrame({"observed_at": ["2026-01-04T00:00Z"], "available_at": ["2026-01-07T12:00Z"],
                              "area": ["NO_2"], "filling_pct": [60], "source": ["SYNTHETIC TEST"]})
        index = pd.date_range("2026-01-07T11:00Z", periods=3, freq="h")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reservoir.csv"
            frame.to_csv(path, index=False)
            joined, _ = read_reservoir(path, self.cfg, index)
            self.assertTrue(pd.isna(joined.reservoir_filling_pct.iloc[0]))
            self.assertEqual(joined.reservoir_filling_pct.iloc[1], 60)
            self.assertTrue(joined.reservoir_deviation_z.isna().all())

    def test_model_scenarios_keep_separate_identities(self):
        index = pd.date_range("2026-01-01", periods=4, freq="h", tz="UTC")
        frame = pd.DataFrame({"timestamp": list(index)*2, "scenario_id": ["A"]*4+["B"]*4,
                              "area": "NO_2", "wind_forecast_MW": [10]*4+[90]*4})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.csv"
            frame.to_csv(path, index=False)
            summary = model_scenario_summary(path, self.cfg, {"wind_forecast_MW": [30, 60]})
            self.assertEqual(set(summary.source), {"model"})
            self.assertEqual(dict(zip(summary.scenario_id, summary.group)), {"A": "lav", "B": "høy"})

    def test_reservoir_normal_requires_three_past_years(self):
        dates = ["2021-01-04T00:00Z", "2022-01-03T00:00Z", "2023-01-02T00:00Z", "2026-01-05T00:00Z"]
        frame = pd.DataFrame({"observed_at": dates, "available_at": dates, "area": "NO_2",
                              "filling_pct": [40, 50, 60, 70], "source": "SYNTHETIC TEST"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reservoir.csv"
            frame.to_csv(path, index=False)
            index = pd.date_range("2026-01-05", periods=1, tz="UTC")
            joined, _ = read_reservoir(path, self.cfg, index)
            # ISO-uke 2 i 2026, mens historikken er uke 1: ingen falsk normal.
            self.assertTrue(joined.reservoir_deviation_z.isna().all())
            frame.loc[3, ["observed_at", "available_at"]] = "2025-12-29T00:00Z"
            frame.to_csv(path, index=False)
            joined, _ = read_reservoir(path, self.cfg, pd.date_range("2025-12-29", periods=1, tz="UTC"))
            self.assertAlmostEqual(joined.reservoir_deviation_z.iloc[0], 2.0)


if __name__ == "__main__":
    unittest.main()
