"""Export observed weekly price–capacity Spearman tables (no data filling).

Run: python -m kraftanalyse.reserve_price_volume_table
Requires booktabs in the thesis preamble for the exported LaTeX fragment.
"""
import json

import numpy as np
import pandas as pd

from .reserve_price_distributions import SOURCE, OUT, ROOT, TZ, START, END


def run():
    destination = ROOT / 'outputs/tables/analysis_2024_2026'
    paths = [destination / ('no2_price_volume_spearman_' + suffix)
             for suffix in ('table.csv', 'details.csv', 'table.tex')]
    if any(path.exists() for path in paths):
        raise FileExistsError('Table outputs already exist; refusing to overwrite.')

    data = pd.read_csv(SOURCE)
    dates = pd.to_datetime(data.week_start, utc=True).dt.tz_convert(TZ)
    assert dates.is_unique and dates.is_monotonic_increasing
    assert dates.ge(START).all() and (dates + pd.DateOffset(weeks=1)).le(END).all()
    # Match the existing figures: assign the year by the local Monday date.
    data['calendar_year'] = dates.dt.year
    metadata = json.loads((ROOT / 'outputs/hourly_2024_2025/tables/column_sources.json').read_text())
    products = [('mFRR', 'Up'), ('mFRR', 'Down'), ('aFRR', 'Up'), ('aFRR', 'Down')]
    periods = [('2024', '2024'), ('2025', '2025'),
               ('2026_partial', '2026*'), ('2024_2026_all', 'Full period')]
    rows, display_rows = [], []
    for product, direction in products:
        key = f'{product.lower()}_{direction.lower()}'
        label = f'{product} CM {direction}'
        for field, unit in [('price_eur_mw', 'EUR/MW per delivery hour'), ('volume_mw', 'MW')]:
            info = metadata[key + '_' + field]
            assert info['area'] == 'NO2' and info['product'] == label and info['unit'] == unit
        price, volume = key + '_price', key + '_procured_volume'
        assert data[volume].dropna().ge(0).all()
        displayed = {'Reserve product': label}
        for period, heading in periods:
            subset = data if period == '2024_2026_all' else data[data.calendar_year.eq(int(period[:4]))]
            pair = subset.dropna(subset=[price, volume])
            x, y = pair[price], pair[volume]
            assert np.isfinite(pair[[price, volume]].to_numpy()).all()
            enough = len(pair) >= 3 and x.nunique() > 1 and y.nunique() > 1
            rho = x.rank().corr(y.rank()) if enough else np.nan
            rows.append(dict(product=product, direction=direction, period=period,
                             spearman_rho=rho, n=len(pair),
                             first_week=pair.week_start.min(), last_week=pair.week_start.max()))
            displayed[heading] = f'{rho:.2f}' if pd.notna(rho) else 'NA'
        display_rows.append(displayed)
    details = pd.DataFrame(rows)
    previous_path = OUT / 'no2_reserve_price_volume_correlations_2024_2026.csv'
    previous = pd.read_csv(previous_path)
    comparison = details.merge(previous, on=['product', 'direction', 'period'],
                               suffixes=('_new', '_old'), validate='one_to_one')
    assert len(comparison) == len(details)
    matches = np.isclose(comparison.spearman_rho_new, comparison.spearman_rho_old,
                         atol=1e-12, rtol=0, equal_nan=True)
    for field in ('n', 'first_week', 'last_week'):
        matches &= comparison[field + '_new'].eq(comparison[field + '_old']).to_numpy()
    if not matches.all():
        print(comparison.loc[~matches].to_string(index=False))
        raise ValueError('Existing results differ; inspect before exporting.')

    table = pd.DataFrame(display_rows)
    latex_rows = [' & '.join(row) + r' \\' for row in table.itertuples(index=False, name=None)]
    latex = '\n'.join([
        r'\begin{table}[htbp]', r'\centering', r'\small',
        r'\caption{Spearman Correlations Between Weekly Reserve Capacity Prices and Procured Volumes in NO2}',
        r'\label{tab:no2-price-volume-spearman}', r'\begin{tabular}{lrrrr}',
        r'\toprule', r'Reserve product & 2024 & 2025 & 2026* & Full period \\',
        r'\midrule', *latex_rows, r'\bottomrule', r'\end{tabular}',
        r'\par\smallskip', r'\begin{minipage}{0.95\linewidth}\footnotesize',
        r'*2026 is partial, through the week beginning 5 October. Years refer to local week-start dates.',
        r'Only jointly observed weeks are used; missing values are not filled.',
        r'Full-period correlations use all paired weeks. Sample sizes and date ranges are supplied in the detailed CSV.',
        r'\end{minipage}', r'\end{table}', ''])
    destination.mkdir(parents=True, exist_ok=True)
    table.to_csv(paths[0], index=False)
    details.to_csv(paths[1], index=False)
    paths[2].write_text(latex, encoding='utf-8')
    print(table.to_string(index=False))
    print('\nPaired sample sizes:')
    print(details.pivot(index=['product', 'direction'], columns='period', values='n').to_string())
    print('\nAll 16 correlations, sample sizes and date ranges match existing results.')
    print(f'Weekly input: {SOURCE}\nComparison: {previous_path}')
    for path in paths:
        print(path)


if __name__ == '__main__':
    run()
