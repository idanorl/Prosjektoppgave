"""Offline weekly Q90 events, 2024 through 14 October 2026. No figures.

Run: python -m kraftanalyse.high_reserve_price_events
NO2 uses >=95% hourly coverage in complete Oslo calendar weeks. Existing
German interval aggregation requires complete weeks. No missing values filled.
"""
import hashlib
import json
import numpy as np
import pandas as pd
from .config import ROOT
from .germany_no2_weekly_plots import weekly, DE_DA

OUT = ROOT/'outputs/analysis_2024_2026'
TZ = 'Europe/Oslo'
START, END = pd.Timestamp('2024-01-01', tz=TZ), pd.Timestamp('2026-10-15', tz=TZ)
PRODUCTS = ['mfrr_up', 'mfrr_down', 'afrr_up', 'afrr_down']


def run():
    hourly_paths = [ROOT/'Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv',
        ROOT/'Data/processed/hourly_2026/20261015T104603847132Z/combined_hourly_2026_reconciled.csv']
    system_path = OUT/'system_state_hydbal_2026_weekly.csv'
    residual_path = ROOT/'Data/processed/germany/load_generation_2024_2025/20261018T162423053264Z/germany_load_generation_2024_2025.csv'
    paths = [*hourly_paths, system_path, DE_DA, residual_path]
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    meta = json.loads((ROOT/'outputs/hourly_2024_2025/tables/column_sources.json').read_text())
    for product in PRODUCTS:
        m = meta[product+'_price_eur_mw']
        expected = ('mFRR' if product.startswith('mfrr') else 'aFRR')+' CM '+product.split('_')[1].title()
        assert m['product'] == expected and m['unit'] == 'EUR/MW per delivery hour'
    columns = [p+suffix for p in PRODUCTS for suffix in ('_price_eur_mw', '_volume_mw')]
    hourly = pd.concat([pd.read_csv(p, usecols=['time_utc', *columns]) for p in hourly_paths], ignore_index=True)
    hourly.index = pd.to_datetime(hourly.pop('time_utc'), utc=True).dt.tz_convert(TZ)
    assert not hourly.index.has_duplicates
    hourly = hourly.loc[(hourly.index >= START) & (hourly.index < END)]
    grid = pd.date_range(START, END, freq='h', inclusive='left')
    assert hourly.index.isin(grid).all()
    hourly = hourly.reindex(grid)
    grouped = hourly.resample('W-MON', label='left', closed='left')
    master, counts = grouped.mean(), grouped.count()
    ends = master.index+pd.DateOffset(weeks=1)
    expected = pd.Series((ends.tz_convert('UTC')-master.index.tz_convert('UTC')).total_seconds()/3600, index=master.index)
    master = master.where(counts.div(expected, axis=0) >= .95).loc[ends <= END]
    master = master.rename(columns={p+s: p+t for p in PRODUCTS for s, t in
        [('_price_eur_mw', '_price'), ('_volume_mw', '_procured_volume')]})
    iso = master.index.isocalendar()
    master.insert(0, 'year', iso.year.to_numpy()); master.insert(1, 'week', iso.week.to_numpy())
    system = pd.read_csv(system_path, index_col='week_start')
    system.index = pd.to_datetime(system.index, utc=True).tz_convert(TZ)
    assert not system.index.has_duplicates
    # Saved before visual interpolation by system_state_hydbal_2026.run:
    # NVE Export, Område=NO2, Hydrologisk balanse, via nve_frame (GWh).
    master['hydbal'] = system.hydbal_gwh.reindex(master.index)
    master['no2_load'] = system.load_actual_no2_mw.reindex(master.index)
    master['no2_day_ahead_price'] = system.da_price_no2_eur_mwh.reindex(master.index)
    for path, column, name in [(DE_DA, 'price_eur_mwh', 'de_lu_day_ahead_price'),
                               (residual_path, 'residual_load_mw', 'de_residual_load')]:
        frame = pd.read_csv(path)
        if path == DE_DA:
            assert frame.unit.eq('EUR/MWh').all()
            frame = frame.rename(columns={'delivery_start_utc': 'start', 'delivery_end_utc': 'end'})
        else:
            frame = frame.rename(columns={'interval_start': 'start', 'interval_end': 'end'})
        frame = frame.rename(columns={column: 'value'})[['start', 'end', 'value']]
        w = weekly(frame, start=START.tz_convert('Europe/Berlin'), end=END.tz_convert('Europe/Berlin'))
        w.index = pd.to_datetime(w.week_start_local, utc=True).dt.tz_convert(TZ)
        master[name] = w.weekly_price.reindex(master.index)
    master.index.name = 'week_start'
    events, summaries, overview = [], [], []
    conditions = ['hydbal', 'no2_load', 'no2_day_ahead_price', 'procured_volume', 'de_lu_day_ahead_price', 'de_residual_load']
    for product in PRODUCTS:
        price = master[product+'_price']
        q90 = price.quantile(.9)
        flag = price.gt(q90).astype('Int64').where(price.notna())
        master[product+'_high_price_event'] = flag
        master[product+'_price_rank'] = price.rank(method='average', ascending=False)
        master[product+'_price_percentile'] = price.rank(method='average', pct=True)*100
        master[product+'_q90'] = q90
        observed = master.loc[price.notna()].copy()
        observed['procured_volume'] = observed[product+'_procured_volume']
        high = observed[product+'_high_price_event'].eq(1)
        years = {f'events_{y}': int((high & observed.year.eq(y)).sum()) for y in (2024, 2025, 2026)}
        overview.append(dict(product=product, n=int(price.count()), q90=q90, events=int(high.sum()), **years))
        event = observed.loc[high, ['year', 'week', product+'_price', product+'_price_percentile', product+'_price_rank', *conditions]].copy()
        event = event.rename(columns={product+'_price': 'reserve_price', product+'_price_percentile': 'reserve_price_percentile', product+'_price_rank': 'reserve_price_rank'})
        event['reserve_product'] = product
        events.append(event.sort_values('reserve_price', ascending=False).reset_index())
        for variable in conditions:
            a, b, full = observed.loc[high, variable].dropna(), observed.loc[~high, variable].dropna(), observed[variable].dropna()
            median = a.median()
            summaries.append(dict(reserve_product=product, variable=variable, q90=q90,
                observed_price_weeks=len(observed), high_price_weeks=int(high.sum()), other_price_weeks=int((~high).sum()),
                high_median=median, other_median=b.median(), high_n=len(a), other_n=len(b),
                high_median_percentile=100*full.le(median).mean() if len(a) and len(full) else np.nan,
                percentile_definition='100 * fraction <= high median among condition-observed, price-observed weeks',
                **years))
    overlaps = []
    for a, b in [('mfrr_up', 'afrr_up'), ('mfrr_down', 'afrr_down'), ('mfrr_up', 'mfrr_down'), ('afrr_up', 'afrr_down')]:
        fa, fb = master[a+'_high_price_event'], master[b+'_high_price_event']
        aa, bb = fa.eq(1).fillna(False), fb.eq(1).fillna(False)
        both, union = int((aa & bb).sum()), int((aa | bb).sum())
        overlaps.append(dict(product_a=a, product_b=b, high_weeks_a=int(aa.sum()), high_weeks_b=int(bb.sum()),
            overlapping_weeks=both, overlap_share=both/union if union else np.nan,
            overlap_definition='intersection / union of high-price weeks (Jaccard)',
            jointly_observed_price_weeks=int((fa.notna() & fb.notna()).sum()),
            a_events_missing_b=int((aa & fb.isna()).sum()), b_events_missing_a=int((bb & fa.isna()).sum())))
    OUT.mkdir(parents=True, exist_ok=True)
    master.to_csv(OUT/'weekly_high_reserve_price_master_2024_2026.csv')
    pd.concat(events, ignore_index=True).to_csv(OUT/'high_reserve_price_events_2024_2026.csv', index=False)
    pd.DataFrame(summaries).to_csv(OUT/'high_reserve_price_conditions_2024_2026.csv', index=False)
    pd.DataFrame(overlaps).to_csv(OUT/'high_reserve_price_overlap_2024_2026.csv', index=False)
    assert hashes == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    print(pd.DataFrame(overview).to_string(index=False))
    print(pd.DataFrame(summaries)[['reserve_product', 'variable', 'high_median', 'other_median', 'high_n', 'other_n']].to_string(index=False))
    print(pd.DataFrame(overlaps).to_string(index=False))
    print('Missing condition weeks:', master[conditions[:3]+conditions[4:]].isna().sum().to_dict())
    print('Weekly rows:', len(master), '; last full week:', master.index.max(), '; output:', OUT)


if __name__ == '__main__':
    run()
