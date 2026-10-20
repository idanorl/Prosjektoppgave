"""Bounded QA only: eight delivery days, never a historical production pipeline.

Raw downloads are exclusive-create and reusable offline. No Norwegian or
German production data are written. Exceptions never print credential URLs.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd
import requests
from entsoe import EntsoeRawClient
from kraftanalyse.config import get_key
from kraftanalyse.fetch import request_with_retry

DATES = ['2024-01-15', '2024-03-31', '2024-10-27', '2025-09-02',
         '2025-09-03', '2025-10-26', '2026-03-29', '2026-10-14']
AREAS = {'50hertz': '10YDE-VE-------2', 'amprion': '10YDE-RWENET---I',
         'tennet': '10YDE-EON------1', 'transnet': '10YDE-ENBW-----N'}
PRODUCTS = {'mfrr': 'A47', 'afrr': 'A51'}


def json_out(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str), encoding='utf-8')


def download(job):
    base, day, product, area = job
    start = pd.Timestamp(day, tz='Europe/Berlin')
    end = start + pd.DateOffset(days=1)
    if area in AREAS:
        path = base / f'{day}_{product}_{area}.zip'
        params = dict(country_code=AREAS[area], start=start, end=end,
                      process_type=PRODUCTS[product], type_marketagreement_type='A01')
        metadata = dict(source='ENTSO-E', documentType='A81', businessType='B95', **params)
    else:
        path = base / f'{day}_{product}_{area}.xlsx'
        url = ('https://www.regelleistung.net/apps/crds/api/v2/tenders/results/'
               f'{area}?productType={"mFRR" if product == "mfrr" else "aFRR"}'
               f'&market=CAPACITY&exportFormat=xlsx&deliveryDate={day}')
        metadata = dict(source='Regelleistung', url=url)
    if path.exists():
        meta = json.loads(path.with_suffix('.json').read_text())
        assert hashlib.sha256(path.read_bytes()).hexdigest() == meta['sha256']
        return dict(file=path.name, status='cached')
    try:
        if area in AREAS:
            client = EntsoeRawClient(api_key=get_key(), timeout=45, retry_count=1)
            payload = request_with_retry(client.query_contracted_reserve_prices_procured_capacity,
                                         **params, attempts=2)
        else:
            response = requests.get(url, timeout=60)
            response.raise_for_status()
            payload = response.content
        # Reject non-archive error pages before treating them as data.
        with ZipFile(BytesIO(payload)) as archive:
            assert archive.namelist()
        with path.open('xb') as handle:
            handle.write(payload)
        metadata.update(retrieved_utc=datetime.now(timezone.utc).isoformat(),
                        sha256=hashlib.sha256(payload).hexdigest())
        json_out(path.with_suffix('.json'), metadata)
        return dict(file=path.name, status='downloaded')
    except Exception as exc:
        return dict(file=path.name, status='error', error_type=type(exc).__name__)


def inspect(base):
    rows = []
    for path in sorted(base.glob('*.zip')):
        day, product, area = path.stem.split('_')
        with ZipFile(path) as archive:
            for member in archive.namelist():
                root = ET.fromstring(archive.read(member))
                for node in root.iter():
                    node.tag = node.tag.split('}')[-1]
                assert root.findtext('type') == 'A81'
                assert root.findtext('process.processType') == PRODUCTS[product]
                assert root.findtext('area_Domain.mRID') == AREAS[area]
                for ts in root.findall('TimeSeries'):
                    curve = ts.findtext('curveType')
                    assert curve in ('A01', 'A03')
                    for period in ts.findall('Period'):
                        start = pd.Timestamp(period.findtext('timeInterval/start'))
                        end = pd.Timestamp(period.findtext('timeInterval/end'))
                        resolution = period.findtext('resolution')
                        step = pd.Timedelta(resolution)
                        points = sorted(period.findall('Point'), key=lambda p: int(p.findtext('position')))
                        for i, point in enumerate(points):
                            position = int(point.findtext('position'))
                            left = start + (position - 1) * step
                            right = ((start + (int(points[i+1].findtext('position'))-1)*step
                                      if i+1 < len(points) else end) if curve == 'A03' else left+step)
                            assert start <= left < right <= end
                            row = dict(day=day, product=product, area=area, domain=AREAS[area],
                                       start_utc=left, end_utc=right, start_local=left.tz_convert('Europe/Berlin'),
                                       end_local=right.tz_convert('Europe/Berlin'), duration_h=(right-left)/pd.Timedelta('1h'),
                                       resolution=resolution, period_start=start, period_end=end,
                                       raw_file=path.name, xml_member=member, document_id=root.findtext('mRID'),
                                       revision=root.findtext('revisionNumber'), timeseries=ts.findtext('mRID'),
                                       position=position, curve=curve, price=point.findtext('procurement_Price.amount'),
                                       volume=point.findtext('quantity'), price_category=point.findtext('imbalance_Price.category'))
                            for field, tag in dict(direction='flowDirection.direction', business='businessType',
                                                   agreement='type_MarketAgreement.type', currency='currency_Unit.name',
                                                   quantity_unit='quantity_Measure_Unit.name',
                                                   standard='standard_MarketProduct.marketProductType',
                                                   source='mktPSRType.psrType').items():
                                row[field] = ts.findtext(tag)
                            rows.append(row)
    data = pd.DataFrame(rows)
    for col in ['price', 'volume']:
        data[col] = pd.to_numeric(data[col], errors='raise')
    data.to_csv(base/'native_steps.csv', index=False)
    quality = []
    for day in DATES:
        start = pd.Timestamp(day, tz='Europe/Berlin').tz_convert('UTC')
        end = (pd.Timestamp(day, tz='Europe/Berlin')+pd.DateOffset(days=1)).tz_convert('UTC')
        for product in PRODUCTS:
            for area in AREAS:
                for direction in ['A01', 'A02']:
                    g = data[(data.day==day)&(data['product']==product)&(data.area==area)&(data.direction==direction)].sort_values('start_utc')
                    gaps = len(g)==0 or g.start_utc.iloc[0]!=start or g.end_utc.iloc[-1]!=end
                    adjacent = all(a==b for a,b in zip(g.end_utc.iloc[:-1], g.start_utc.iloc[1:]))
                    quality.append(dict(day=day,product=product,area=area,direction=direction,
                                        n=len(g),expected_hours=(end-start)/pd.Timedelta('1h'),
                                        covered_hours=g.duration_h.sum(),complete=not gaps and adjacent,
                                        duplicate_starts=int(g.start_utc.duplicated().sum()),
                                        missing_prices=int(g.price.isna().sum()),missing_volumes=int(g.volume.isna().sum()),
                                        negative_volumes=int((g.volume<0).sum())))
    pd.DataFrame(quality).to_csv(base/'coverage.csv',index=False)
    comparison=[]
    for day in DATES:
        for product in PRODUCTS:
            files=[base/f'{day}_{product}_{kind}.xlsx' for kind in ['aggregated','anonymous']]
            if not all(f.exists() for f in files):
                continue
            aggregated,bids=[pd.read_excel(f) for f in files]
            for _,ref in aggregated.iterrows():
                label=ref['PRODUCT']; direction='A01' if label.startswith('POS') else 'A02'
                start_hour=int(label.split('_')[1]); end_hour=int(label.split('_')[2])
                left=(pd.Timestamp(day)+pd.Timedelta(hours=start_hour)).tz_localize('Europe/Berlin').tz_convert('UTC')
                right=(pd.Timestamp(day)+pd.Timedelta(hours=end_hour)).tz_localize('Europe/Berlin').tz_convert('UTC')
                g=data[(data.day==day)&(data['product']==product)&(data.direction==direction)&(data.start_utc==left)&(data.end_utc==right)]
                awarded=bids[(bids.PRODUCT==label)&(bids.COUNTRY=='DE')]
                volume=awarded['ALLOCATED_CAPACITY_[MW]'].sum(min_count=1)
                weighted=(awarded['ALLOCATED_CAPACITY_[MW]']*awarded['CAPACITY_PRICE_[(EUR/MW)/h]']).sum(min_count=1)/volume if volume>0 else float('nan')
                average=ref.get('GERMANY_AVERAGE_CAPACITY_PRICE_[(EUR/MW)/h]',float('nan'))
                complete=len(g)==4 and g.area.nunique()==4
                same_price=complete and g.price.nunique(dropna=False)==1
                rate=g.price.iloc[0]/(pd.Timedelta(g.resolution.iloc[0])/pd.Timedelta('1h')) if same_price else float('nan')
                comparison.append(dict(day=day,product=product,block=label,duration_h=(right-left)/pd.Timedelta('1h'),
                                       four_areas=complete,same_price=same_price,entsoe_price_rate=rate,
                                       reference_average=average,weighted_awarded_de=weighted,
                                       entsoe_volume=g.volume.sum(min_count=4) if complete else float('nan'),
                                       awarded_de=volume,awarded_all=bids[bids.PRODUCT==label]['ALLOCATED_CAPACITY_[MW]'].sum(min_count=1),
                                       price_difference=rate-average,volume_difference=g.volume.sum()-volume if complete else float('nan')))
    pd.DataFrame(comparison).to_csv(base/'comparison.csv',index=False)
    print('QA output:',base,flush=True)
    print(pd.DataFrame(quality).groupby('day')[['complete','n']].agg({'complete':'sum','n':'sum'}).to_string())
    print(pd.DataFrame(comparison).groupby(['day','product']).agg(n=('block','size'),
          areas_ok=('four_areas','sum'),same_price=('same_price','sum'),
          max_price_difference=('price_difference',lambda x:x.abs().max()),
          max_volume_difference=('volume_difference',lambda x:x.abs().max())).to_string())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    if not args.offline:
        jobs=[(args.output,day,product,area) for day in DATES for product in PRODUCTS
              for area in [*AREAS,'aggregated','anonymous']]
        results=[]
        with ThreadPoolExecutor(max_workers=3) as pool:
            for result in pool.map(download,jobs):
                results.append(result);print(result,flush=True)
        json_out(args.output/'requests_manifest.json',results)
    inspect(args.output)
