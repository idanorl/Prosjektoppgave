"""German actual load and solar/wind, 2024–2025; no interpolation or analysis.

Run: python -m kraftanalyse.germany_load_generation [--snapshot ID] [--offline]
Uses the shared ENTSO-E downloader and interval parser/aggregation functions.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import xml.etree.ElementTree as ET

import pandas as pd
from entsoe.mappings import Area

from .config import ROOT
from .fetch import fetch_one, json_write
from .germany_data import TZ
from .intervals import aggregate, clean_intervals

EIC = '10Y1001A1001A83F'  # Germany country domain, not the DE-LU bidding zone.
START = pd.Timestamp('2024-01-01', tz=TZ).tz_convert('UTC')
END = pd.Timestamp('2026-01-01', tz=TZ).tz_convert('UTC')
SPECS = [dict(product=column, column=column, method=method, kwargs=kwargs,
              args=['DE'], unit='MW', basis='actual', expected_domain=EIC)
         for column, method, kwargs in (
             ('actual_load_mw', 'query_load', {}),
             ('solar_mw', 'query_generation', {'psr_type': 'B16'}),
             ('wind_onshore_mw', 'query_generation', {'psr_type': 'B19'}),
             ('wind_offshore_mw', 'query_generation', {'psr_type': 'B18'}))]


def combine(frames):
    """Use the finest common supported grid; never upsample a coarser source.

    Shared aggregation requires 100% observed duration for each output value.
    Missing slots stay NaN. Original explicit source intervals are kept separately.
    A03 constants cover their explicit XML validity interval; this is not gap filling.
    """
    seconds = max(float(frame.resolution_s.max()) for frame in frames.values())
    step = pd.Timedelta(seconds=seconds)
    if seconds not in (900, 1800, 3600):
        raise ValueError('Unexpected source resolution; inspect before combining.')
    table = pd.DataFrame({column: aggregate(frame, START, END, freq=step)
                          for column, frame in frames.items()})
    table['wind_total_mw'] = table.wind_onshore_mw + table.wind_offshore_mw
    table['vre_generation_mw'] = table.wind_total_mw + table.solar_mw
    table['residual_load_mw'] = table.actual_load_mw - table.vre_generation_mw
    table.index.name = 'interval_start'
    table = table.reset_index()
    table.insert(1, 'interval_end', table.interval_start + step)
    table['interval_start_local'] = table.interval_start.dt.tz_convert(TZ).astype(str)
    table['interval_end_local'] = table.interval_end.dt.tz_convert(TZ).astype(str)
    return table, seconds


def run(snapshot=None, offline=False):
    if Area.DE.value != EIC:
        raise ValueError('Installed Germany domain differs from expected country EIC.')
    if offline and not snapshot:
        raise ValueError('Offline mode requires --snapshot.')
    snapshot = snapshot or pd.Timestamp.now(tz='UTC').strftime('%Y%m%dT%H%M%S%fZ')
    if not re.fullmatch(r'\d{8}T\d{12}Z', snapshot):
        raise ValueError('Invalid snapshot ID.')
    relative = f'germany/load_generation_2024_2025/{snapshot}'
    raw, interim, output = (ROOT/f'Data/{kind}/{relative}' for kind in ('raw', 'interim', 'processed'))
    raw.mkdir(parents=True, exist_ok=True)
    settings = dict(snapshot=snapshot, domain=EIC, geography='Germany', timezone=TZ,
                    start_utc=str(START), end_exclusive_utc=str(END), chunk_days=14)
    config_path = raw/'snapshot.json'
    if config_path.exists():
        if json.loads(config_path.read_text(encoding='utf-8')) != settings:
            raise ValueError('Snapshot settings mismatch.')
    else:
        json_write(config_path, settings)
    print('Snapshot:', snapshot, flush=True)

    def fetch(job):
        year, spec, probe = job
        left = pd.Timestamp(f'{year}-01-01', tz=TZ).tz_convert('UTC')
        right = left+pd.Timedelta(days=14) if probe else pd.Timestamp(f'{year+1}-01-01', tz=TZ).tz_convert('UTC')
        cfg = dict(area='DE', raw_root=raw/str(year), start_ts=left, end_ts=right,
                   chunk_days=14, allow_legacy=False)
        return fetch_one(cfg, spec, offline)

    # Reused by the full run: do not repeat requests for the initial validation.
    with ThreadPoolExecutor(max_workers=3) as pool:
        probes = list(pool.map(fetch, [(2024, spec, True) for spec in SPECS]))
    if any(frame.empty or any(m['status'] in ('validation_error', 'http_error', 'network_error', 'not_cached')
                             for m in manifest) for _, frame, manifest in probes):
        raise ValueError('Initial Germany-domain/source check failed; no full download attempted.')
    print('All four actual series returned Germany country-domain MW data.', flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(fetch, [(year, spec, False) for year in (2024, 2025) for spec in SPECS]))
    manifest = [record for _, _, records in results for record in records]
    errors = [m for m in manifest if m['status'] in ('validation_error', 'http_error', 'network_error', 'not_cached')]
    if errors:
        raise ValueError(f'{len(errors)} incomplete/invalid requests; resume the same snapshot before processing.')
    # Verify immutable raw checksums and actual (A16) document types.
    inventory = {}
    for record in manifest:
        if 'path' not in record:
            continue
        path = ROOT/record['path']
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        if checksum != record['sha256']:
            raise ValueError('Raw checksum mismatch.')
        root = ET.fromstring(path.read_text(encoding='utf-8'))
        for node in root.iter():
            node.tag = node.tag.split('}')[-1]
        expected = 'A65' if record['column'] == 'actual_load_mw' else 'A75'
        if root.findtext('type') != expected or root.findtext('process.processType') != 'A16':
            raise ValueError('Unexpected actual load/generation document metadata.')
        inventory[record['path']] = checksum
    frames = {}
    interim.mkdir(parents=True, exist_ok=True)
    for spec in SPECS:
        column = spec['column']
        frame = clean_intervals(pd.concat([f for s, f, _ in results if s['column'] == column], ignore_index=True))
        if frame.empty or frame.value.lt(0).any():
            raise ValueError(f'{column}: empty source or negative MW values.')
        frame.to_csv(interim/f'{column}_source_intervals.csv', index=False)
        frames[column] = frame
    table, seconds = combine(frames)
    if table.duplicated(['interval_start', 'interval_end']).any():
        raise ValueError('Duplicate processed interval keys.')
    coverage = []
    for year, group in table.groupby(table.interval_start.dt.tz_convert(TZ).dt.year):
        for column in [s['column'] for s in SPECS]+['wind_total_mw', 'vre_generation_mw', 'residual_load_mw']:
            coverage.append(dict(year=int(year), variable=column, expected_intervals=len(group),
                                 valid_intervals=int(group[column].notna().sum()),
                                 missing_intervals=int(group[column].isna().sum())))
    output.mkdir(parents=True, exist_ok=True)
    table.to_csv(output/'germany_load_generation_2024_2025.csv', index=False)
    json_write(output/'metadata.json', dict(**settings, unit='MW', source_files=inventory,
        source_resolution_seconds={c: sorted(f.resolution_s.unique().tolist()) for c, f in frames.items()},
        output_resolution_seconds=seconds, coverage=coverage,
        alignment='Finest common supported resolution; duration-weighted MW with 100% coverage. A03 constants apply only within explicit XML validity intervals; no interpolation or missing-data filling.',
        geography_policy='All four source variables use Germany country domain; no DE-LU or control-area mixing.',
        missing_policy='Missing intervals remain empty in CSV; derived values require every component.'))
    print(pd.DataFrame(coverage).to_string(index=False), flush=True)
    print('Output:', output, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot')
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    run(args.snapshot, args.offline)
