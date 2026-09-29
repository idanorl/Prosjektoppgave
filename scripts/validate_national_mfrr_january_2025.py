"""Temporary standalone QA. Run with the project Python; --offline reuses QA cache.

Only writes Data/validation/national_mfrr_january_2025. No currency conversion.
Uses the production parser in an isolated module instance so its NO2 domain
constant can be set per zone without changing production files or module state.
"""
import argparse
import hashlib
import importlib.util
from io import BytesIO
from pathlib import Path
import sys
from datetime import datetime, timezone
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from entsoe import EntsoeRawClient
from entsoe.mappings import Area
from entsoe.exceptions import NoMatchingDataError
from kraftanalyse.config import ROOT, get_key
from kraftanalyse.fetch import request_with_retry, json_write

OUT = ROOT / 'Data/validation/national_mfrr_january_2025'
START = pd.Timestamp('2025-01-01', tz='Europe/Oslo').tz_convert('UTC')
END = pd.Timestamp('2025-02-01', tz='Europe/Oslo').tz_convert('UTC')


def run(offline=False):
    OUT.mkdir(parents=True, exist_ok=True)
    # Defer value validation so negative/nonfinite values can be counted below.
    # The parser still validates document type, domain, units and hourly periods.
    spec = importlib.util.spec_from_file_location('kraftanalyse._qa_capacity', ROOT / 'kraftanalyse/reserve_capacity.py')
    parser = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(parser)
    parser.validate_capacity = lambda frame: frame.copy()
    client = None
    summaries, checks, deliveries, manifest = [], [], [], []
    for number in range(1, 6):
        area = f'NO{number}'
        api_area = f'NO_{number}'
        parser.DOMAIN = Area[api_area].value
        frames = []
        left = START
        while left < END:
            right = min(left + pd.Timedelta(days=7), END)
            offset = 0
            while True:
                path = OUT / 'raw' / area / f'{left:%Y%m%dT%H%M}_{right:%Y%m%dT%H%M}_{offset}.zip'
                record = dict(area=area, domain=parser.DOMAIN, start=str(left), end=str(right),
                              offset=offset, document='A81', process='A47', contract='A01')
                try:
                    if path.exists():
                        payload = path.read_bytes()
                    elif offline:
                        raise RuntimeError('QA cache missing')
                    else:
                        if client is None:
                            client = EntsoeRawClient(api_key=get_key(), timeout=45, retry_count=1)
                        print(f'Downloading {area}: {left} to {right}, offset {offset}', flush=True)
                        payload = request_with_retry(client.query_contracted_reserve_prices_procured_capacity,
                            api_area, start=left, end=right, process_type='A47',
                            type_marketagreement_type='A01', offset=offset)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(payload)
                        json_write(path.with_suffix('.json'), dict(record, downloaded_at=datetime.now(timezone.utc).isoformat(),
                                   sha256=hashlib.sha256(payload).hexdigest()))
                    frame, documents = parser.parse_capacity(payload, 'A47')
                    duplicate_count = frame.attrs.get('identical_duplicates_removed', 0)
                    # Restore conflict rows for explicit QA (not for summation).
                    conflicts = frame.attrs.get('excluded_conflicts', [])
                    if conflicts:
                        frame = pd.concat([frame, pd.DataFrame(conflicts)], ignore_index=True)
                    record.update(status='ok', documents=documents,
                                  identical_duplicates_removed=duplicate_count)
                    frame['time_utc'] = pd.to_datetime(frame.time_utc, utc=True)
                    frames.append(frame.loc[(frame.time_utc >= left) & (frame.time_utc < right)])
                    with ZipFile(BytesIO(payload)) as archive:
                        count = sum(n.lower().endswith('.xml') for n in archive.namelist())
                except NoMatchingDataError:
                    record['status'] = 'no_matching_data'
                    count = 0
                except Exception as exc:
                    # Exception strings may contain request URLs/API keys. Never log them.
                    record.update(status='failed', error_type=type(exc).__name__)
                    count = 0
                manifest.append(record)
                json_write(OUT / 'download_manifest.json', manifest)
                if count < 100:
                    break
                offset += 100
            left = right
        frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=parser.COLUMNS)
        for direction in ['up', 'down']:
            part = frame.loc[frame.direction.eq(direction)].copy()
            part['time_utc'] = pd.to_datetime(part.time_utc, utc=True)
            duplicates = part.duplicated('time_utc', keep=False)
            missing = pd.date_range(START, END, freq='h', inclusive='left').difference(part.time_utc)
            valid = part.price_eur_mw.notna() & part.volume_mw.notna() & ~duplicates & part.volume_mw.ge(0)
            finite = ~part[['price_eur_mw', 'volume_mw']].isin([float('inf'), -float('inf')]).any(axis=1)
            valid &= finite
            part['area'] = area
            part['included_in_value'] = valid
            part['procurement_value_eur'] = (part.price_eur_mw * part.volume_mw).where(valid)
            deliveries.append(part)
            checks.append(dict(area=area, direction=direction, expected_periods=744,
                n_observations=len(part), valid_paired_periods=int(valid.sum()),
                missing_delivery_periods=len(missing), duplicate_timestamp_rows=int(duplicates.sum()),
                missing_prices=int(part.price_eur_mw.isna().sum()), missing_volumes=int(part.volume_mw.isna().sum()),
                negative_volumes=int(part.volume_mw.lt(0).sum()), nonfinite_rows=int((~finite).sum())))
            pd.DataFrame({'missing_time_utc': missing}).to_csv(OUT / f'missing_periods_{area}_{direction}.csv', index=False)
            summaries.append(dict(area=area, direction=direction, month='2025-01', n_observations=len(part),
                mean_price_eur_mw=part.price_eur_mw.mean(), mean_volume_mw=part.volume_mw.mean(),
                procurement_value_eur=part.procurement_value_eur.sum(min_count=1)))
    summary, quality = pd.DataFrame(summaries), pd.DataFrame(checks)
    summary.to_csv(OUT / 'area_direction_month.csv', index=False)
    quality.to_csv(OUT / 'quality_checks.csv', index=False)
    pd.concat(deliveries, ignore_index=True).to_csv(OUT / 'delivery_period_values.csv', index=False)
    complete = bool(quality.valid_paired_periods.eq(744).all() and all(r['status'] == 'ok' for r in manifest))
    totals = {f'national_{d}_eur': summary.loc[summary.direction.eq(d), 'procurement_value_eur'].sum(min_count=5) for d in ['up', 'down']}
    totals['national_total_eur'] = totals['national_up_eur'] + totals['national_down_eur']
    for direction in ['up', 'down']:
        totals[f'no2_{direction}_eur'] = summary.loc[summary.area.eq('NO2') & summary.direction.eq(direction), 'procurement_value_eur'].iloc[0]
    totals['no2_total_eur'] = totals['no2_up_eur'] + totals['no2_down_eur']
    totals['no2_share'] = totals['no2_total_eur'] / totals['national_total_eur'] if totals['national_total_eur'] > 0 else float('nan')
    totals['complete_coverage'] = complete
    json_write(OUT / 'totals.json', totals)
    print(summary.to_string(index=False))
    print(quality.to_string(index=False))
    print(totals)
    print('Exact duplicate rows removed by source parser:', sum(r.get('identical_duplicates_removed', 0) for r in manifest))
    print('Values are EUR, sum(price * MW) per hourly delivery; no duration or FX factor.')
    print('Complete national reconstruction' if complete else 'INCOMPLETE QA: totals are not a validated complete national cost.')
    return 0 if complete else 2


if __name__ == '__main__':
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument('--offline', action='store_true')
    sys.exit(run(arguments.parse_args().offline))
