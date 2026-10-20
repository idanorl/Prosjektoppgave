"""Only TenneT-published mFRR/aFRR capacity prices for 2024 or 2025, at source block level.

Run as a module. A81 returns quantity alongside price; original ZIPs are kept,
but quantities are neither parsed nor exported. No national area aggregation.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pandas as pd
from entsoe import EntsoeRawClient
from .config import ROOT, get_key
from .fetch import request_with_retry, json_write

EIC = '10YDE-EON------1'
TZ = 'Europe/Berlin'
PRODUCTS = {'mFRR': 'A47', 'aFRR': 'A51'}
START = pd.Timestamp('2024-01-01', tz=TZ).tz_convert('UTC')
END = pd.Timestamp('2025-01-01', tz=TZ).tz_convert('UTC')


def parse_prices(payload, product, raw_file):
    """Retain explicit A03 steps. Never infer boundaries by merging equal prices."""
    documents = {}
    with ZipFile(BytesIO(payload)) as archive:
        for member in archive.namelist():
            if not member.lower().endswith('.xml'):
                continue
            root = ET.fromstring(archive.read(member))
            for node in root.iter():
                node.tag = node.tag.split('}')[-1]
            identity = root.findtext('mRID') or member
            revision = int(root.findtext('revisionNumber', '1'))
            if identity in documents and revision == documents[identity][0]:
                if ET.tostring(root) != ET.tostring(documents[identity][1]):
                    raise ValueError('Conflicting XML with identical document ID/revision.')
            if identity not in documents or revision > documents[identity][0]:
                documents[identity] = revision, root, member
    rows = []
    for identity, (revision, root, member) in documents.items():
        if (root.findtext('type'), root.findtext('process.processType'), root.findtext('area_Domain.mRID')) != ('A81', PRODUCTS[product], EIC):
            raise ValueError('Unexpected document, reserve process or control area.')
        for ts in root.findall('TimeSeries'):
            fields = {name: ts.findtext(tag) for name, tag in {
                'business_type':'businessType', 'market_agreement':'type_MarketAgreement.type',
                'currency':'currency_Unit.name', 'quantity_unit':'quantity_Measure_Unit.name',
                'standard_product':'standard_MarketProduct.marketProductType',
                'reserve_source':'mktPSRType.psrType', 'curve_type':'curveType'}.items()}
            direction = {'A01':'Up','A02':'Down'}.get(ts.findtext('flowDirection.direction'))
            if direction is None or fields['business_type'] != 'B95' or fields['market_agreement'] != 'A01':
                raise ValueError('Unexpected capacity product or direction.')
            curve = fields['curve_type']
            if curve not in ('A01', 'A03'):
                raise ValueError('Unknown curve; no intervals will be guessed.')
            for period in ts.findall('Period'):
                begin = pd.Timestamp(period.findtext('timeInterval/start'))
                end = pd.Timestamp(period.findtext('timeInterval/end'))
                resolution = period.findtext('resolution')
                step = pd.Timedelta(resolution)
                if begin.tzinfo is None or end.tzinfo is None or step <= pd.Timedelta(0):
                    raise ValueError('Invalid temporal metadata.')
                points = sorted(period.findall('Point'), key=lambda p: int(p.findtext('position')))
                positions = [int(p.findtext('position')) for p in points]
                if len(set(positions)) != len(positions):
                    raise ValueError('Duplicate XML positions.')
                for i, point in enumerate(points):
                    left = begin+(positions[i]-1)*step
                    right = ((begin+(positions[i+1]-1)*step if i+1<len(points) else end)
                             if curve=='A03' else left+step)
                    if not begin <= left < right <= end:
                        raise ValueError('Invalid source interval.')
                    value = point.findtext('procurement_Price.amount')
                    raw_price = float(value) if value is not None else float('nan')
                    category = point.findtext('imbalance_Price.category')
                    # Only the previously verified publication convention permits conversion.
                    verified = (resolution=='PT15M' and curve=='A03' and category=='A06'
                                and fields['currency']=='EUR' and fields['quantity_unit']=='MAW'
                                and fields['standard_product']=='A01' and fields['reserve_source']=='A04')
                    duration = (right-left)/pd.Timedelta('1h')
                    local_left, local_right = left.tz_convert(TZ), right.tz_convert(TZ)
                    regular = (local_left.minute==0 and local_right.minute==0
                               and local_left.hour in (0,4,8,12,16,20)
                               and local_right.tz_localize(None)-local_left.tz_localize(None)==pd.Timedelta('4h'))
                    flags = []
                    if not verified:
                        flags.append('unverified_price_basis')
                    if not regular:
                        flags.append('review_product_boundaries')
                    rows.append(dict(product=product,direction=direction,
                        delivery_start_utc=left,delivery_end_utc=right,
                        delivery_start_local=local_left.isoformat(),delivery_end_local=local_right.isoformat(),
                        product_duration_hours=duration,price=raw_price*4 if verified else raw_price,
                        price_unit='EUR/MW/h' if verified else 'unverified_source_unit',
                        source_price=raw_price,source_price_unit='EUR/MW/ISP' if verified else 'unverified',
                        source_resolution=resolution,price_category=category,
                        control_area='TenneT',control_area_eic=EIC,source='ENTSO-E',
                        price_scope='TenneT control-area publication',
                        quality_flag=';'.join(flags) or 'ok',raw_file=raw_file,xml_member=member,
                        document_id=identity,revision=revision,timeseries_id=ts.findtext('mRID'),
                        xml_period_start=begin,xml_period_end=end,xml_position=positions[i],**fields))
    if not rows:
        raise ValueError('No price observations returned.')
    return pd.DataFrame(rows)


def tidy(frames, start=START, end=END):
    data = pd.concat(frames,ignore_index=True)
    data = data[(data.delivery_start_utc>=start)&(data.delivery_end_utc<=end)].copy()
    keys=['product','direction','delivery_start_utc','delivery_end_utc']
    comparison=['price','source_price','price_unit','source_resolution','price_category','quality_flag']
    duplicate_rows = int(data.duplicated(keys).sum())
    for _,g in data[data.duplicated(keys,keep=False)].groupby(keys):
        if any(g[c].nunique(dropna=False)>1 for c in comparison):
            raise ValueError('Conflicting duplicate price blocks; inspect original ZIPs.')
    data=data.drop_duplicates(keys).sort_values(keys).reset_index(drop=True)
    return data,duplicate_rows


def qa(data,duplicates,start=START,end=END):
    summary=[]; gaps=[]
    for product in PRODUCTS:
        for direction in ['Up','Down']:
            g=data[(data['product']==product)&(data.direction==direction)].sort_values('delivery_start_utc')
            cursor=start
            for row in g.itertuples():
                if row.delivery_start_utc<cursor:
                    raise ValueError('Overlapping source price intervals.')
                if row.delivery_start_utc>cursor:
                    gaps.append(dict(product=product,direction=direction,start=cursor,end=row.delivery_start_utc))
                cursor=row.delivery_end_utc
            if cursor<end:
                gaps.append(dict(product=product,direction=direction,start=cursor,end=end))
            summary.append(dict(product=product,direction=direction,blocks=len(g),
                first_start=g.delivery_start_utc.min(),last_end=g.delivery_end_utc.max(),
                durations_hours=sorted(g.product_duration_hours.unique().tolist()),
                source_resolutions=sorted(g.source_resolution.unique()),price_units=sorted(g.price_unit.unique()),
                missing_prices=int(g.price.isna().sum()),minimum_price=g.price.min(),maximum_price=g.price.max(),
                flagged_blocks=int((g.quality_flag!='ok').sum())))
    return dict(series=summary,unexpected_gaps=gaps,identical_duplicate_source_rows_removed=duplicates,
                structural_flags=data.loc[data.quality_flag!='ok',
                    ['product','direction','delivery_start_local','delivery_end_local','product_duration_hours','quality_flag']].to_dict('records'),
                interpretation='Explicit source steps; flagged longer steps are not confirmed distinct market products.',
                processed_duplicate_keys=int(data.duplicated(['product','direction','delivery_start_utc','delivery_end_utc']).sum()),
                coverage_start_local=start.tz_convert(TZ).isoformat(),coverage_end_local_exclusive=end.tz_convert(TZ).isoformat())


def run(snapshot=None,offline=False,year=2024):
    if year not in (2024,2025):
        raise ValueError("Only 2024 and 2025 are supported.")
    start=pd.Timestamp(f"{year}-01-01",tz=TZ).tz_convert("UTC")
    end=pd.Timestamp(f"{year+1}-01-01",tz=TZ).tz_convert("UTC")
    if offline and not snapshot:
        raise ValueError('--offline requires --snapshot.')
    snapshot=snapshot or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    if not re.fullmatch(r'\d{8}T\d{12}Z',snapshot):
        raise ValueError('Invalid snapshot ID.')
    raw=ROOT/f'Data/raw/germany/capacity_prices_{year}'/snapshot
    output=ROOT/f'Data/processed/germany/capacity_prices_{year}'/snapshot
    raw.mkdir(parents=True,exist_ok=True); output.mkdir(parents=True,exist_ok=True)
    bounds=pd.date_range(f'{year}-01-01',f'{year+1}-01-01',freq='MS',tz=TZ)
    jobs=[(product,left,right) for product in PRODUCTS for left,right in zip(bounds[:-1],bounds[1:])]
    def fetch(job):
        product,left,right=job
        path=raw/f'{product}_{left:%Y%m}.zip';meta_path=path.with_suffix('.json')
        if path.exists():
            metadata=json.loads(meta_path.read_text())
            if hashlib.sha256(path.read_bytes()).hexdigest()!=metadata['sha256']:
                raise ValueError('Raw checksum mismatch.')
        else:
            if offline:
                raise ValueError('Missing raw chunk in offline mode.')
            client=EntsoeRawClient(api_key=get_key(),timeout=60,retry_count=1)
            params=dict(country_code=EIC,start=left,end=right,process_type=PRODUCTS[product],type_marketagreement_type='A01')
            try:
                payload=request_with_retry(client.query_contracted_reserve_prices_procured_capacity,**params,attempts=3)
            except Exception as exc:
                raise RuntimeError(f'{product} {left:%Y-%m}: {type(exc).__name__}; URL suppressed.') from None
            # Parsing also validates that this is a usable ZIP/XML response.
            parse_prices(payload,product,str(path.relative_to(ROOT)))
            with path.open('xb') as handle:
                handle.write(payload)
            json_write(meta_path,dict(document_type='A81',business_type='B95',**params,
                retrieved_utc=datetime.now(timezone.utc).isoformat(),sha256=hashlib.sha256(payload).hexdigest()))
        print(f'{product} {left:%Y-%m}: raw available',flush=True)
        return parse_prices(path.read_bytes(),product,str(path.relative_to(ROOT)))
    print('Snapshot:',snapshot,flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        frames=list(pool.map(fetch,jobs))
    data,duplicates=tidy(frames,start,end);report=qa(data,duplicates,start,end)
    data.to_csv(output/f'tennet_capacity_prices_{year}.csv',index=False)
    json_write(output/'qa.json',report)
    json_write(output/'metadata.json',dict(snapshot=snapshot,year=year,start_utc=start,end_utc=end,
        timezone=TZ,control_area_eic=EIC,scope='TenneT publication, not asserted Germany-wide',
        conversion='PT15M/A03/A06/EUR/MAW/A01/A04 matching verified reference: source price * 4 -> EUR/MW/h',
        volume_policy='A81 raw responses contain quantities; no quantities parsed or exported',
        temporal_policy='Explicit source steps retained; no interpolation, resampling or equal-price merging'))
    print(json.dumps(report,indent=2,default=str),flush=True)
    print('Output:',output,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--year',type=int,choices=(2024,2025),default=2024)
    parser.add_argument('--snapshot')
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args()
    run(snapshot=args.snapshot,offline=args.offline,year=args.year)
