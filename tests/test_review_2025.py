"""Regresjonstester for brukerens 2025-arbeidsflyt (uten nettverk)."""
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from requests import HTTPError, Response

from kraftanalyse.analyse_correlations_2025 import TARGET, correlation_table, weekly_table
from kraftanalyse.fetch import request_with_retry
from kraftanalyse.process_local_sources_2025 import HOURS, INFLOW, nve_frame, statnett_frame


class CommandLineTests(unittest.TestCase):
    def test_download_forwards_options_and_incomplete_exit_status(self):
        from analyse_2025 import main
        with patch("kraftanalyse.download_entsoe_2025.download_data", return_value=2) as download:
            status = main(["download", "--product", "wind", "--offline", "--chunk-days", "7"])
        self.assertEqual(status, 2)
        download.assert_called_once_with(
            ["wind_actual", "wind_forecast"], offline=True, chunk_days=7
        )

    def test_analysis_does_not_start_download(self):
        from analyse_2025 import main
        with patch("kraftanalyse.analyse_correlations_2025.main") as analyse, patch(
            "kraftanalyse.download_entsoe_2025.download_data"
        ) as download:
            self.assertEqual(main(["analyse"]), 0)
        analyse.assert_called_once_with()
        download.assert_not_called()


class ReviewTests(unittest.TestCase):
    def raw_statnett(self):
        return pd.DataFrame({"Datetime Start": ["01.01.2025 00:00:00 +01:00"],
                             "Datetime End": ["01.01.2025 01:00:00 +01:00"], "Elspot Area": ["NO2"],
                             "Direction": ["Up"], "Volume (MW)": [10], "Price (EUR/MW)": [0]})

    def hydro(self):
        return nve_frame(pd.DataFrame({"Område": ["NO2"]*52, "År": [2025]*52, "Uke": range(1, 53),
                                       INFLOW: [100]*52, "Hydrologisk balanse": [10]*52, "Magasinavvik": [-2]*52}))

    def test_statnett_zero_is_preserved_and_missing_is_not_zero(self):
        result = statnett_frame(self.raw_statnett())
        self.assertEqual(len(result), 8760)
        self.assertEqual(result[TARGET].iloc[0], 0)
        self.assertTrue(pd.isna(result[TARGET].iloc[1]))

    def test_statnett_duplicate_and_wrong_duration_rejected(self):
        raw = self.raw_statnett()
        with self.assertRaises(ValueError):
            statnett_frame(pd.concat([raw, raw]))
        raw["Datetime End"] = "01.01.2025 02:00:00 +01:00"
        with self.assertRaises(ValueError):
            statnett_frame(raw)

    def test_nve_rejects_fractional_and_duplicate_week(self):
        df = pd.DataFrame({"Område": ["NO2"], "År": [2025], "Uke": [1.5], INFLOW: [1],
                           "Hydrologisk balanse": [1], "Magasinavvik": [1]})
        with self.assertRaises(ValueError):
            nve_frame(df)
        df["Uke"] = 1
        with self.assertRaises(ValueError):
            nve_frame(pd.concat([df, df]))

    def test_weekly_aggregation_excludes_partial_year_edges_and_handles_dst(self):
        hourly = pd.DataFrame({TARGET: 10., "mfrr_up_volume_mw": 100.}, index=HOURS)
        result, quality = weekly_table(hourly, self.hydro())
        self.assertEqual(int(result[TARGET].count()), 51)
        self.assertIn(167, quality.expected_hours.values)
        self.assertIn(169, quality.expected_hours.values)
        self.assertTrue(pd.isna(result[TARGET].iloc[0]))
        self.assertTrue(pd.isna(result[TARGET].iloc[-1]))
        self.assertEqual(result.useful_inflow_gwh.dropna().iloc[0], 100)

    def test_missing_day_excludes_its_week(self):
        hourly = pd.DataFrame({TARGET: 10., "mfrr_up_volume_mw": 100.}, index=HOURS)
        hourly.loc["2025-11-05T23:00Z":"2025-11-06T22:00Z", TARGET] = np.nan
        result, _ = weekly_table(hourly, self.hydro())
        self.assertEqual(int(result[TARGET].count()), 50)

    def test_differences_do_not_bridge_missing_weeks(self):
        index = pd.date_range("2025-01-06", periods=6, freq="7D", tz="UTC")
        df = pd.DataFrame({TARGET: [1, 2, np.nan, 8, 10, 12], "da_price_EUR_MWh": range(6),
                           "wind_actual_MW": range(6), "useful_inflow_gwh": range(6),
                           "mfrr_up_price_median_eur_mw": range(6),
                           "mfrr_up_positive_volume_price_eur_mw": range(6)}, index=index)
        rows = correlation_table(df)
        n = rows.loc[(rows.driver == "da_price_EUR_MWh") & (rows.transformation == "consecutive_week_change"), "n_weeks"].iloc[0]
        self.assertEqual(n, 3)

    def test_retry_only_transient_http_errors(self):
        response = Response()
        response.status_code = 503
        method = Mock(side_effect=[HTTPError(response=response), "ok"])
        with patch("kraftanalyse.fetch.time.sleep"):
            self.assertEqual(request_with_retry(method), "ok")
        self.assertEqual(method.call_count, 2)
        response.status_code = 400
        method = Mock(side_effect=HTTPError(response=response))
        with patch("kraftanalyse.fetch.time.sleep"), self.assertRaises(HTTPError):
            request_with_retry(method)
        self.assertEqual(method.call_count, 1)


if __name__ == "__main__":
    unittest.main()
