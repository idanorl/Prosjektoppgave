"""2024–2025 contracted capacity in MW; reuse A81 archives before downloading.

Run: python -m kraftanalyse.germany_capacity_volumes [--snapshot ID] [--offline]
Area observations retain explicit source intervals. National sums require all
four areas and use only the union of their published interval boundaries.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np
import pandas as pd
from entsoe import EntsoeRawClient

from .config import ROOT, get_key
from .fetch import request_with_retry, json_write
from .germany_capacity_prices_2024 import PRODUCTS, TZ

# Same control-area domains as the existing bounded German validation.
AREAS = {'50Hertz': '10YDE-VE-------2', 'Amprion': '10YDE-RWENET---I',
         'TenneT': '10YDE-EON------1', 'TransnetBW': '10YDE-ENBW-----N'}
START = pd.Timestamp('2024-01-01', tz=TZ).tz_convert('UTC')
END = pd.Timestamp('2026-01-01', tz=TZ).tz_convert('UTC')
KEYS = ['reserve_product', 'direction', 'control_area', 'interval_start', 'interval_end']


def parse_quantities(payload, product, area, raw_file):
    """Read quantity, not price; A03 positions delimit explicit validity steps."""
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
            previous = documents.get(identity)
            if previous and revision == previous[0] and ET.tostring(root) != ET.tostring(previous[1]):
                raise ValueError('Conflicting XML document revisions.')
            if previous is None or revision > previous[0]:
                documents[identity] = revision, root, member
    rows = []
    for identity, (revision, root, member) in documents.items():
        if (root.findtext('type'), root.findtext('process.processType'), root.findtext('area_Domain.mRID')) != ('A81', PRODUCTS[product], AREAS[area]):
            raise ValueError('Unexpected A81 process/control area.')
        for ts in root.findall('TimeSeries'):
            direction = {'A01': 'Up', 'A02': 'Down'}.get(ts.findtext('flowDirection.direction'))
            if (ts.findtext('businessType'), ts.findtext('type_MarketAgreement.type'), ts.findtext('quantity_Measure_Unit.name')) != ('B95', 'A01', 'MAW') or direction is None:
                raise ValueError('Unexpected capacity definition or quantity unit.')
            curve = ts.findtext('curveType')
            if curve not in ('A01', 'A03'):
                raise ValueError('Unsupported source curve.')
            for period in ts.findall('Period'):
                begin = pd.Timestamp(period.findtext('timeInterval/start'))
                end = pd.Timestamp(period.findtext('timeInterval/end'))
                resolution = period.findtext('resolution')
                step = pd.Timedelta(resolution)
                if begin.tzinfo is None or end.tzinfo is None or step <= pd.Timedelta(0):
                    raise ValueError('Invalid source temporal metadata.')
                points = sorted(period.findall('Point'), key=lambda p: int(p.findtext('position')))
                positions = [int(p.findtext('position')) for p in points]
                if len(set(positions)) != len(positions):
                    raise ValueError('Duplicate XML positions.')
                for i, point in enumerate(points):
                    left = begin + (positions[i]-1)*step
                    right = ((begin+(positions[i+1]-1)*step if i+1 < len(points) else end)
                             if curve == 'A03' else left+step)
                    if not begin <= left < right <= end:
                        raise ValueError('Invalid source interval.')
                    value = point.findtext('quantity')
                    quantity = float(value) if value is not None else float('nan')
                    if quantity < 0 or np.isinf(quantity):
                        raise ValueError('Negative/nonfinite capacity quantity.')
                    rows.append(dict(interval_start=left, interval_end=right,
                        reserve_product=product, direction=direction, control_area=area,
                        procured_capacity_mw=quantity, source_resolution=resolution,
                        raw_file=raw_file, xml_member=member, document_id=identity,
                        revision=revision, timeseries_id=ts.findtext('mRID'), xml_position=positions[i]))
    if not rows:
        raise ValueError('No capacity quantities returned.')
    return pd.DataFrame(rows)


def local_archives():
    """Only relevant price/volume archives and the already validated samples."""
    for year in (2024, 2025):
        yield from (ROOT/f'Data/raw/germany/capacity_prices_{year}').glob('*/*.zip')
    yield from (ROOT/'Data/raw/germany/capacity_volumes_2024_2025').glob('*/*.zip')
    yield from (ROOT/'Data/validation/germany_reserve_sample').glob('*/*.zip')
    for path in (ROOT/'Data/validation/germany_reserve_regimes').glob('*/*.zip'):
        if path.name.startswith(('2024-', '2025-')):
            yield path


def read_archive(path):
    metadata = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != metadata['sha256']:
        raise ValueError('Raw checksum mismatch: '+str(path))
    domain = metadata.get('country_code', metadata.get('controlArea_Domain'))
    process = metadata.get('process_type', metadata.get('processType'))
    area = next(k for k, v in AREAS.items() if v == domain)
    product = next(k for k, v in PRODUCTS.items() if v == process)
    left, right = (pd.Timestamp(metadata[k]).tz_convert('UTC') for k in ('start', 'end'))
    return product, area, left, right, parse_quantities(payload, product, area, str(path.relative_to(ROOT))), metadata['sha256']


def missing_jobs(available):
    """Exclude existing request coverage, including intrinsic source gaps."""
    days = pd.date_range('2024-01-01', '2026-01-01', freq='D', tz=TZ)
    jobs = []
    for product in PRODUCTS:
        for area in AREAS:
            ranges = [(l, r) for p, a, l, r in available if p == product and a == area]
            pending = None
            for left, right in zip(days[:-1], days[1:]):
                missing = not any(l <= left and right <= r for l, r in ranges)
                if pending is not None and (not missing or left.day == 1):
                    jobs.append((product, area, pending, left)); pending = None
                if missing and pending is None:
                    pending = left
            if pending is not None:
                jobs.append((product, area, pending, days[-1]))
    return jobs


def national_totals(data):
    """Align explicit boundaries, never create a regular/artificial time grid."""
    frames = []
    for (product, direction), group in data.groupby(['reserve_product', 'direction']):
        boundaries = pd.DatetimeIndex(sorted(set(group.interval_start) | set(group.interval_end) | {START, END}))
        left, right = boundaries[:-1], boundaries[1:]
        values = pd.DataFrame(index=left)
        for area in AREAS:
            g = group[group.control_area == area].sort_values('interval_start')
            index = pd.IntervalIndex.from_arrays(g.interval_start, g.interval_end, closed='left')
            positions = index.get_indexer(left)
            result = np.full(len(left), np.nan)
            present = positions >= 0
            result[present] = g.procured_capacity_mw.to_numpy()[positions[present]]
            values[area] = result
        frames.append(pd.DataFrame(dict(interval_start=left, interval_end=right,
            reserve_product=product, direction=direction,
            procured_capacity_mw=values.sum(axis=1, min_count=4).to_numpy(),
            available_control_areas=values.notna().sum(axis=1).to_numpy())))
    return pd.concat(frames, ignore_index=True)


def run(snapshot=None, offline=False):
    snapshot = snapshot or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    if not re.fullmatch(r'\d{8}T\d{12}Z', snapshot):
        raise ValueError('Invalid snapshot ID.')
    raw = ROOT/'Data/raw/germany/capacity_volumes_2024_2025'/snapshot
    output = ROOT/'Data/processed/germany/capacity_volumes_2024_2025'/snapshot
    frames, available, manifest = [], [], []
    for path in sorted(local_archives()):
        product, area, left, right, frame, checksum = read_archive(path)
        frames.append(frame); available.append((product, area, left, right))
        manifest.append(dict(path=str(path.relative_to(ROOT)), sha256=checksum, reused=True))
    jobs = missing_jobs(available)
    print(f'Snapshot: {snapshot}; reused archives: {len(manifest)}; missing requests: {len(jobs)}', flush=True)
    if offline and jobs:
        raise ValueError('Missing local request coverage; offline mode cannot download.')
    raw.mkdir(parents=True, exist_ok=True)

    def fetch(job):
        product, area, left, right = job
        path = raw/f'{product}_{area}_{left:%Y%m%d}_{right:%Y%m%d}.zip'
        params = dict(country_code=AREAS[area], start=left, end=right,
                      process_type=PRODUCTS[product], type_marketagreement_type='A01')
        client = EntsoeRawClient(api_key=get_key(), timeout=60, retry_count=1)
        try:
            payload = request_with_retry(client.query_contracted_reserve_prices_procured_capacity, **params, attempts=3)
        except Exception as exc:
            raise RuntimeError(f'{product}/{area}/{left:%Y-%m-%d}: {type(exc).__name__}; URL suppressed.') from None
        frame = parse_quantities(payload, product, area, str(path.relative_to(ROOT)))
        with path.open('xb') as handle:
            handle.write(payload)
        checksum = hashlib.sha256(payload).hexdigest()
        json_write(path.with_suffix('.json'), dict(documentType='A81', businessType='B95', **params,
            sha256=checksum, retrieved_utc=datetime.now(timezone.utc).isoformat()))
        print(f'{product} {area} {left:%Y-%m-%d}–{right:%Y-%m-%d}: saved', flush=True)
        return frame, dict(path=str(path.relative_to(ROOT)), sha256=checksum, reused=False)

    with ThreadPoolExecutor(max_workers=3) as pool:
        for frame, record in pool.map(fetch, jobs):
            frames.append(frame); manifest.append(record)
    data = pd.concat(frames, ignore_index=True)
    data = data[(data.interval_start >= START) & (data.interval_end <= END)].copy()
    duplicate_count = int(data.duplicated(KEYS).sum())
    for _, g in data[data.duplicated(KEYS, keep=False)].groupby(KEYS):
        if g.procured_capacity_mw.nunique(dropna=False) != 1:
            raise ValueError('Conflicting duplicate quantities; no automatic resolution.')
    data = data.drop_duplicates(KEYS).sort_values(KEYS).reset_index(drop=True)
    for _, g in data.groupby(['reserve_product', 'direction', 'control_area']):
        g = g.sort_values('interval_start')
        if (g.interval_start.iloc[1:].reset_index(drop=True) < g.interval_end.iloc[:-1].reset_index(drop=True)).any():
            raise ValueError('Overlapping quantity intervals.')
    expected = {(p, d, a) for p in PRODUCTS for d in ('Up', 'Down') for a in AREAS}
    if set(data.groupby(['reserve_product', 'direction', 'control_area']).groups) != expected:
        raise ValueError('Missing product/direction/control area.')

    # Reuse completed official-reference checks, rather than repeating research.
    evidence = ROOT/'Data/validation/germany_reserve_regimes/20261016/comparison.csv'
    check = pd.read_csv(evidence)
    check = check[check.day.str.startswith(('2024-', '2025-'))]
    if len(check) != 144 or not check.four_areas.all() or not check.volume_difference.eq(0).all():
        raise ValueError('Existing additive-volume validation is incomplete or failed.')
    total = national_totals(data)
    # Confirm the reused reference evidence still matches this output's inputs.
    for row in check.itertuples():
        direction, hour, end_hour = row.block.split('_')
        left = (pd.Timestamp(row.day)+pd.Timedelta(hours=int(hour))).tz_localize(TZ).tz_convert('UTC')
        right = (pd.Timestamp(row.day)+pd.Timedelta(hours=int(end_hour))).tz_localize(TZ).tz_convert('UTC')
        selected = total[(total.reserve_product.str.lower() == row.product)
            & (total.direction == ('Up' if direction == 'POS' else 'Down'))
            & (total.interval_start >= left) & (total.interval_end <= right)]
        hours = (selected.interval_end-selected.interval_start)/pd.Timedelta('1h')
        if (not np.isclose(hours.sum(), (right-left)/pd.Timedelta('1h'))
                or selected.procured_capacity_mw.isna().any()
                or not np.isclose((selected.procured_capacity_mw*hours).sum()/hours.sum(), row.awarded_de)):
            raise ValueError('Current area sums disagree with existing reference validation.')
    coverage = []
    for area, frame in [(a, data[data.control_area == a]) for a in AREAS] + [('Germany', total)]:
        for (product, direction), g in frame.groupby(['reserve_product', 'direction']):
            for year in (2024, 2025):
                left = pd.Timestamp(f'{year}-01-01', tz=TZ).tz_convert('UTC')
                right = pd.Timestamp(f'{year+1}-01-01', tz=TZ).tz_convert('UTC')
                selected = g[(g.interval_start < right) & (g.interval_end > left)]
                valid = selected[selected.procured_capacity_mw.notna()]
                hours = ((valid.interval_end.clip(upper=right)-valid.interval_start.clip(lower=left))/pd.Timedelta('1h')).sum()
                coverage.append(dict(control_area=area, reserve_product=product, direction=direction,
                    year=year, observations=len(selected), covered_hours=hours,
                    missing_hours=(right-left)/pd.Timedelta('1h')-hours))
    output.mkdir(parents=True, exist_ok=True)
    data.to_csv(output/'control_area_capacity_volumes_2024_2025.csv', index=False)
    total.to_csv(output/'germany_capacity_volumes_2024_2025.csv', index=False)
    pd.DataFrame(coverage).to_csv(output/'coverage.csv', index=False)
    total[total.procured_capacity_mw.isna()].to_csv(output/'missing_national_intervals.csv', index=False)
    json_write(output/'metadata.json', dict(snapshot=snapshot, start=START, end_exclusive=END,
        timezone=TZ, unit='MW', domains=AREAS, inputs=manifest,
        scope='Sum of contracted capacity published for the four German control areas; not national demand.',
        aggregation='Sum all four MW quantities at union of explicit source boundaries; missing if any area missing.',
        temporal_policy='A01/A03 source intervals; no equal-value merging, interpolation or inferred market products.',
        additive_evidence=str(evidence.relative_to(ROOT)), validated_reference_blocks=len(check),
        maximum_reference_volume_difference_mw=float(check.volume_difference.abs().max()),
        identical_duplicate_rows_removed=duplicate_count, unexpected_duplicate_keys=0,
        negative_volumes=int(data.procured_capacity_mw.lt(0).sum())))
    print(pd.DataFrame(coverage).query("control_area == 'Germany'").to_string(index=False))
    print('Output:', output, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot')
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    run(args.snapshot, args.offline)
