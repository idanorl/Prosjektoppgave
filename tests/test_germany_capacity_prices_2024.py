"""Small offline checks for block preservation, DST and price-basis safeguards."""
from io import BytesIO
import unittest
import pandas as pd
from zipfile import ZipFile
from kraftanalyse.germany_capacity_prices_2024 import parse_prices, tidy, qa


def fixture(start='2024-01-01T23:00Z', end='2024-01-02T07:00Z', positions=(1,17), resolution='PT15M'):
    points=''.join(f'<Point><position>{p}</position><procurement_Price.amount>2</procurement_Price.amount><imbalance_Price.category>A06</imbalance_Price.category></Point>' for p in positions)
    xml=f'''<Balancing_MarketDocument><mRID>test</mRID><type>A81</type>
    <process.processType>A47</process.processType><area_Domain.mRID>10YDE-EON------1</area_Domain.mRID>
    <TimeSeries><businessType>B95</businessType><type_MarketAgreement.type>A01</type_MarketAgreement.type>
    <flowDirection.direction>A01</flowDirection.direction><currency_Unit.name>EUR</currency_Unit.name>
    <quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name><curveType>A03</curveType>
    <standard_MarketProduct.marketProductType>A01</standard_MarketProduct.marketProductType>
    <mktPSRType.psrType>A04</mktPSRType.psrType><Period><timeInterval><start>{start}</start>
    <end>{end}</end></timeInterval><resolution>{resolution}</resolution>{points}</Period></TimeSeries></Balancing_MarketDocument>'''
    memory=BytesIO()
    with ZipFile(memory,'w') as archive:
        archive.writestr('test.xml',xml)
    return memory.getvalue()


class CapacityPriceTests(unittest.TestCase):
    def test_2025_bounds_are_independent_of_default_2024(self):
        data=parse_prices(fixture('2024-12-31T23:00Z','2025-01-01T07:00Z'),'mFRR','test.zip')
        start=pd.Timestamp('2024-12-31T23:00Z')
        end=pd.Timestamp('2025-12-31T23:00Z')
        result,duplicates=tidy([data],start,end)
        self.assertEqual(len(result),2)
        self.assertEqual(len(tidy([data])[0]),0)
        report=qa(result,duplicates,start,end)
        self.assertEqual(report['coverage_start_local'],'2025-01-01T00:00:00+01:00')
        self.assertEqual(report['coverage_end_local_exclusive'],'2026-01-01T00:00:00+01:00')

    def test_equal_prices_keep_two_blocks_and_conflicts_fail(self):
        data=parse_prices(fixture(),'mFRR','test.zip')
        self.assertEqual(len(data),2)
        self.assertEqual(data.price.tolist(),[8,8])
        self.assertEqual(data.source_price.tolist(),[2,2])
        self.assertNotIn('volume',data.columns)
        unique,duplicates=tidy([data,data])
        self.assertEqual((len(unique),duplicates),(2,2))
        with self.assertRaises(ValueError):
            tidy([data,data.assign(price=9)])

    def test_dst_uses_elapsed_time_and_local_boundaries(self):
        for start,end,hours in [('2024-03-30T23:00Z','2024-03-31T02:00Z',3),
                                ('2024-10-26T22:00Z','2024-10-27T03:00Z',5)]:
            row=parse_prices(fixture(start,end,(1,)),'mFRR','test.zip').iloc[0]
            self.assertEqual(row.product_duration_hours,hours)
            self.assertEqual(row.quality_flag,'ok')

    def test_unknown_resolution_is_not_converted(self):
        data=parse_prices(fixture(positions=(1,),resolution='PT60M'),'mFRR','test.zip')
        self.assertEqual(data.price.iloc[0],2)
        self.assertEqual(data.price_unit.iloc[0],'unverified_source_unit')
        self.assertIn('unverified_price_basis',data.quality_flag.iloc[0])


if __name__=='__main__':
    unittest.main()
