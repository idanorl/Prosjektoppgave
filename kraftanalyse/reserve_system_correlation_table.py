"""Export annual observed-week correlations; run with python -m kraftanalyse.reserve_system_correlation_table."""
import csv
import hashlib

import numpy as np
import pandas as pd

from .reserve_system_screening import read, coefficients, SOURCE, OUT, ROOT


def run(pooled=False):
    destination = ROOT / 'outputs/tables/analysis_2024_2026'
    scope = 'pooled' if pooled else 'annual'
    table_path = destination / f'no2_{scope}_system_spearman_table.csv'
    detail_path = destination / f'no2_{scope}_system_correlation_details.csv'
    if table_path.exists() or detail_path.exists():
        raise FileExistsError('Refusing to overwrite existing table outputs.')
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    data = read(SOURCE)
    data = data[data.index.year.isin([2024, 2025, 2026])]
    assert data.index.is_monotonic_increasing and (data.index.dayofweek == 0).all()
    products = [('mFRR', 'Up'), ('mFRR', 'Down'), ('aFRR', 'Up'), ('aFRR', 'Down')]
    variables = [('no2_day_ahead_price', 'NO2 day-ahead price'),
                 ('no2_load', 'NO2 load'), ('hydbal', 'Hydrological balance')]
    title = 'Annual Spearman Correlations Between Weekly Reserve Capacity Prices and System Conditions in NO2 (2024–2026)'
    note = '*2026 includes available weeks only. Correlations are calculated from paired weekly observations within each calendar year. Correlation does not imply causation.'
    if pooled:
        title = title.replace('Annual', 'Pooled')
        note = '2026 includes available weeks only. Correlations use all paired observed weeks, not averages of annual correlations. Correlation does not imply causation.'
    header = ['System variable'] + [f'{p} {d}' for p, d in products]
    display, details = [[title], []], []
    for year in (('2024_2026_all',) if pooled else (2024, 2025, 2026)):
        # Local Monday year matches the existing weekly screening conventions.
        annual = data if pooled else data[data.index.year == year]
        display.extend([[str(year) + ('*' if year == 2026 else '')], header])
        for variable, label in variables:
            row = [label]
            for product, direction in products:
                price = f'{product.lower()}_{direction.lower()}_price'
                pair = annual[[price, variable]].dropna()
                assert np.isfinite(pair.to_numpy()).all()
                pearson, spearman = coefficients(pair)
                reason = ('Fewer than three paired weeks' if len(pair) < 3 else
                          'At least one variable is constant' if pair.nunique().lt(2).any() else '')
                details.append(dict(year=year, product=product, direction=direction,
                                    reserve_product=f'{product} CM {direction}',
                                    variable=variable, system_variable=label,
                                    spearman_rho=spearman, pearson_r=pearson, n=len(pair),
                                    first_week=str(pair.index.min()) if len(pair) else '',
                                    last_week=str(pair.index.max()) if len(pair) else '',
                                    missing_reason=reason))
                row.append(f'{spearman:.2f}' if pd.notna(spearman) else '—')
            display.append(row)
        display.append([])
    display.append([note])
    result = pd.DataFrame(details)
    previous_path = OUT / 'no2_reserve_system_correlations_2024_2026.csv'
    previous = pd.read_csv(previous_path)
    result['period'] = '2024_2026_all' if pooled else result.year.map({2024: '2024', 2025: '2025', 2026: '2026_partial'})
    comparison = result.merge(previous, on=['product', 'direction', 'variable', 'period'],
                              suffixes=('_new', '_old'), validate='one_to_one')
    assert len(comparison) == (12 if pooled else 36)
    matches = comparison.n_new.eq(comparison.n_old).to_numpy(copy=True)
    for coefficient in ('pearson_r', 'spearman_rho'):
        matches &= np.isclose(comparison[coefficient + '_new'], comparison[coefficient + '_old'],
                              atol=1e-12, rtol=0, equal_nan=True)
    if not matches.all():
        print(comparison.loc[~matches].to_string(index=False))
        raise ValueError('Differences from existing screening results require review.')
    destination.mkdir(parents=True, exist_ok=True)
    with table_path.open('w', newline='', encoding='utf-8-sig') as handle:
        csv.writer(handle).writerows(row + [''] * (5 - len(row)) for row in display)
    result.drop(columns='period').to_csv(detail_path, index=False, encoding='utf-8-sig')
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == digest
    for row in display:
        print(' | '.join(row))
    print(f'\nAll {len(comparison)} Spearman/Pearson results and sample sizes match existing screening results.')
    if pooled:
        print(result[['reserve_product', 'system_variable', 'spearman_rho', 'pearson_r', 'n']].round(3).to_string(index=False))
    print(result.groupby(['year', 'product']).n.agg(['min', 'max']).to_string())
    print(f'\nSource: {SOURCE}\nComparison: {previous_path}\n{table_path}\n{detail_path}')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pooled', action='store_true', help='Calculate full-period correlations instead of annual correlations.')
    run(pooled=parser.parse_args().pooled)
