"""Small checks for native quantity intervals and four-area summation."""
from io import BytesIO
import unittest
from zipfile import ZipFile

import pandas as pd

from kraftanalyse.germany_capacity_volumes import AREAS, START, national_totals, parse_quantities, missing_jobs


class CapacityVolumesTests(unittest.TestCase):
    def test_a03_quantity_keeps_explicit_steps_and_dst_duration(self):
        xml = '''<doc><type>A81</type><process.processType>A47</process.processType>
        <area_Domain.mRID>10YDE-EON------1</area_Domain.mRID><TimeSeries>
        <businessType>B95</businessType><type_MarketAgreement.type>A01</type_MarketAgreement.type>
        <quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name>
        <flowDirection.direction>A01</flowDirection.direction><curveType>A03</curveType>
        <Period><timeInterval><start>2024-03-30T23:00Z</start><end>2024-03-31T06:00Z</end></timeInterval>
        <resolution>PT15M</resolution><Point><position>1</position><quantity>100</quantity></Point>
        <Point><position>13</position><quantity>100</quantity></Point></Period></TimeSeries></doc>'''
        buffer = BytesIO()
        with ZipFile(buffer, 'w') as archive:
            archive.writestr('test.xml', xml)
        data = parse_quantities(buffer.getvalue(), 'mFRR', 'TenneT', 'test.zip')
        self.assertEqual(len(data), 2)  # Equal quantities must not be merged.
        self.assertEqual(((data.interval_end-data.interval_start)/pd.Timedelta('1h')).tolist(), [3, 4])
        self.assertEqual(data.procured_capacity_mw.tolist(), [100, 100])

    def test_sum_requires_all_areas_and_uses_source_boundaries(self):
        rows = []
        for i, area in enumerate(AREAS):
            rows.append(dict(interval_start=START, interval_end=START+pd.Timedelta(hours=4 if i else 8),
                reserve_product='mFRR', direction='Up', control_area=area, procured_capacity_mw=10*(i+1)))
        total = national_totals(pd.DataFrame(rows))
        self.assertEqual(total.procured_capacity_mw.iloc[0], 100)
        self.assertTrue(pd.isna(total.procured_capacity_mw.iloc[1]))
        self.assertEqual(total.available_control_areas.iloc[1], 1)
        self.assertEqual(total.interval_end.iloc[0], START+pd.Timedelta('4h'))

    def test_requests_exclude_cached_days(self):
        day = pd.Timestamp('2024-01-15', tz='Europe/Berlin')
        jobs = missing_jobs([('mFRR', 'Amprion', day, day+pd.DateOffset(days=1))])
        selected = [(left, right) for p, a, left, right in jobs if p == 'mFRR' and a == 'Amprion']
        self.assertFalse(any(left <= day < right for left, right in selected))
        self.assertEqual(selected[0][1], day)


if __name__ == '__main__':
    unittest.main()
