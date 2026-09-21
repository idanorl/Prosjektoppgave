"""Små metodekontroller for den nye timeanalysen, uten nettverk/rådata."""
from io import BytesIO
import unittest
from zipfile import ZipFile

import numpy as np
import pandas as pd

from kraftanalyse.hourly_data import PRODUCTS
from kraftanalyse.hourly_plots import monthly_values, paired_statistics
from kraftanalyse.reserve_capacity import parse_capacity


def payload(curve="A03", domain="10YNO-2--------T", resolution="PT60M"):
    xml = f'''<Balancing_MarketDocument><mRID>test</mRID><revisionNumber>1</revisionNumber>
    <type>A81</type><process.processType>A47</process.processType><area_Domain.mRID>{domain}</area_Domain.mRID>
    <TimeSeries><businessType>B95</businessType><type_MarketAgreement.type>A01</type_MarketAgreement.type>
    <currency_Unit.name>EUR</currency_Unit.name><quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name>
    <flowDirection.direction>A01</flowDirection.direction><curveType>{curve}</curveType><Period>
    <timeInterval><start>2025-01-01T00:00Z</start><end>2025-01-01T03:00Z</end></timeInterval>
    <resolution>{resolution}</resolution>
    <Point><position>1</position><quantity>10</quantity><procurement_Price.amount>2</procurement_Price.amount></Point>
    <Point><position>3</position><quantity>20</quantity><procurement_Price.amount>4</procurement_Price.amount></Point>
    </Period></TimeSeries></Balancing_MarketDocument>'''
    memory = BytesIO()
    with ZipFile(memory, "w") as archive:
        archive.writestr("document.xml", xml)
    return memory.getvalue()


class HourlyTests(unittest.TestCase):
    def test_explicit_step_curve_differs_from_missing_hour(self):
        steps, _ = parse_capacity(payload(), "A47")
        points, _ = parse_capacity(payload(curve="A01"), "A47")
        self.assertEqual(steps.price_eur_mw.tolist(), [2, 2, 4])
        self.assertEqual(steps.volume_mw.tolist(), [10, 10, 20])
        self.assertEqual(len(points), 2)

    def test_geography_product_and_unverified_price_resolution_rejected(self):
        for content, process in [(payload(domain="wrong"), "A47"), (payload(), "A51"),
                                 (payload(resolution="PT15M"), "A47")]:
            with self.assertRaises(ValueError):
                parse_capacity(content, process)

    def test_value_is_sum_of_products_not_product_of_means(self):
        index = pd.date_range("2025-01-01", periods=3, freq="h", tz="Europe/Oslo").tz_convert("UTC")
        frame = pd.DataFrame(index=index)
        for product in PRODUCTS:
            frame[f"{product}_price_eur_mw"] = [2, 4, np.nan]
            frame[f"{product}_volume_mw"] = [10, 20, 30]
        result = monthly_values(frame, .5, .95).iloc[0]
        self.assertEqual(result.observed_value_eur, 100)
        self.assertEqual(result.illustrative_value_eur, 50)
        self.assertEqual(result.paired_hours, 2)
        self.assertEqual(result.expected_hours, 744)
        self.assertFalse(result.meets_coverage)

    def test_conflicting_auction_does_not_remove_good_hours_or_select_latest(self):
        with ZipFile(BytesIO(payload())) as archive:
            xml = archive.read("document.xml").decode()
        other = xml.replace("<mRID>test</mRID>", "<mRID>another-auction</mRID>").replace("<quantity>10</quantity>", "<quantity>99</quantity>")
        memory = BytesIO()
        with ZipFile(memory, "w") as archive:
            archive.writestr("first.xml", xml)
            archive.writestr("second.xml", other)
        frame, _ = parse_capacity(memory.getvalue(), "A47")
        self.assertEqual(frame.volume_mw.tolist(), [20])
        self.assertEqual(len(frame.attrs["excluded_conflicts"]), 4)

    def test_missing_month_not_zero_and_dst_hour_counts(self):
        for start, end, expected in [("2025-03-01", "2025-04-01", 743), ("2025-10-01", "2025-11-01", 745)]:
            index = pd.date_range(start, end, freq="h", tz="Europe/Oslo", inclusive="left").tz_convert("UTC")
            frame = pd.DataFrame(np.nan, index=index, columns=[f"{p}_{f}" for p in PRODUCTS for f in ["price_eur_mw", "volume_mw"]])
            result = monthly_values(frame, .5, .95).iloc[0]
            self.assertEqual(result.expected_hours, expected)
            self.assertTrue(pd.isna(result.observed_value_eur))

    def test_pairwise_missing_and_constant_series(self):
        _, stats = paired_statistics(pd.Series([1, 2, 3, 4]), pd.Series([2, np.nan, 6, 8]))
        self.assertEqual(stats["n"], 3)
        self.assertAlmostEqual(stats["pearson_r"], 1)
        _, constant = paired_statistics(pd.Series([1, 1, 1]), pd.Series([2, 3, 4]))
        self.assertTrue(np.isnan(constant["pearson_r"]))


if __name__ == "__main__":
    unittest.main()
