"""Observed weekly NO2 HydBal/load states; no reclassification of NVE states.

Run: python -m kraftanalyse.hydbal_state_analysis
Uses the existing NO2 convention: ISO Monday weeks, >=95% observed hourly
coverage, complete calendar weeks. Equal one-hour intervals give duration-
weighted means, with 167/169-hour DST weeks handled in Europe/Oslo.
"""
import hashlib
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

from .config import ROOT

HYDRO = ROOT/'Data/processed/no2_hydbal_states_2024_2025.csv'
HOURLY = ROOT/'Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv'
META = ROOT/'outputs/hourly_2024_2025/tables/column_sources.json'
OUT = ROOT/'outputs/system_state/hydbal_2024_2025'
STATES = ['Low', 'Medium', 'High']
COLORS = ['#b56838', '#748e99', '#286887']
TZ = 'Europe/Oslo'
PRICE = 'mfrr_up_price_eur_mw_h'


def save(fig, name):
    fig.tight_layout()
    for ext in ('png', 'pdf'):
        buffer = BytesIO()
        fig.savefig(buffer, format=ext, dpi=200, bbox_inches='tight')
        temporary = OUT/f'.export.{ext}.tmp'
        temporary.write_bytes(buffer.getvalue())
        temporary.replace(OUT/f'{name}.{ext}')
    plt.close(fig)


def run():
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (HYDRO, HOURLY, META)}
    meta = json.loads(META.read_text(encoding='utf-8'))
    assert meta['mfrr_up_price_eur_mw']['unit'] == 'EUR/MW per delivery hour'
    assert meta['mfrr_up_price_eur_mw']['product'] == 'mFRR CM Up'
    assert meta['load_actual_no2_mw']['unit'] == 'MW'
    hydro = pd.read_csv(HYDRO)
    assert hydro.year.isin([2024, 2025]).all() and not hydro.duplicated(['year', 'week']).any()
    assert hydro.hydbal_state.dropna().isin(STATES).all()
    hydro['key'] = pd.to_datetime(hydro.week_start, utc=True).dt.tz_convert(TZ)
    assert all((r.key.isocalendar().year, r.key.isocalendar().week, r.key.weekday()) == (r.year, r.week, 0)
               for r in hydro.itertuples())
    hourly = pd.read_csv(HOURLY, usecols=['time_utc', 'mfrr_up_price_eur_mw', 'load_actual_no2_mw'])
    hourly.index = pd.to_datetime(hourly.pop('time_utc'), utc=True).dt.tz_convert(TZ)
    start, end = pd.Timestamp('2024-01-01', tz=TZ), pd.Timestamp('2026-01-01', tz=TZ)
    hourly = hourly.loc[(hourly.index >= start) & (hourly.index < end)].sort_index()
    assert not hourly.index.has_duplicates
    grid = pd.date_range(start, end, freq='h', inclusive='left')
    assert hourly.index.isin(grid).all()
    hourly = hourly.reindex(grid).rename(columns={'mfrr_up_price_eur_mw': PRICE, 'load_actual_no2_mw': 'no2_load_mw'})
    grouping = dict(rule='W-MON', label='left', closed='left')
    means = hourly.resample(**grouping).mean()
    counts = hourly.resample(**grouping).count()
    ends = means.index + pd.DateOffset(weeks=1)
    expected = pd.Series((ends.tz_convert('UTC')-means.index.tz_convert('UTC')).total_seconds()/3600, index=means.index)
    coverage = counts.div(expected, axis=0)
    means = means.where(coverage >= .95).where(pd.Series(ends <= end, index=means.index), axis=0)
    table = hydro.merge(means, left_on='key', right_index=True, how='left', validate='one_to_one')
    table = table.merge(coverage.add_suffix('_coverage'), left_on='key', right_index=True, how='left', validate='one_to_one')
    matched = table[['hydbal', 'hydbal_state', PRICE, 'no2_load_mw']].notna().all(axis=1)
    low, high = table.loc[matched, 'no2_load_mw'].quantile([.3333, .6667])
    table['load_state'] = pd.Series(pd.NA, index=table.index, dtype='string')
    table.loc[matched & (table.no2_load_mw < low), 'load_state'] = 'Low'
    table.loc[matched & table.no2_load_mw.ge(low) & table.no2_load_mw.lt(high), 'load_state'] = 'Medium'
    table.loc[matched & table.no2_load_mw.ge(high), 'load_state'] = 'High'
    table['matched'] = matched
    sample = table.loc[matched].copy()
    summaries = []
    for state in STATES:
        g = sample[sample.hydbal_state == state]
        p = g[PRICE]
        summaries.append(dict(hydbal_state=state, n=len(g), mean=p.mean(), median=p.median(),
            p25=p.quantile(.25), p75=p.quantile(.75), p90=p.quantile(.90),
            n_2024=int(g.year.eq(2024).sum()), n_2025=int(g.year.eq(2025).sum()),
            load_p3333_mw=low, load_p6667_mw=high))
    summary = pd.DataFrame(summaries)
    OUT.mkdir(parents=True, exist_ok=True)
    table.drop(columns='key').to_csv(OUT/'no2_weekly_hydbal_load_mfrr_up_2024_2025.csv', index=False)
    summary.to_csv(OUT/'no2_mfrr_up_hydbal_state_statistics_2024_2025.csv', index=False)

    fig, axes = plt.subplots(3, 1, sharex=True, figsize=(12, 8))
    fig.suptitle('NO2 hydrological balance and mFRR upward capacity price, 2024–2025')
    axes[0].plot(table.key, table.hydbal, color='#888888', lw=1)
    for state, color in zip(STATES, COLORS):
        g = table[table.hydbal_state == state]
        axes[0].scatter(g.key, g.hydbal, color=color, s=20, label=state, zorder=3)
    axes[0].set_ylabel('NO2 hydrological balance [GWh]')
    axes[0].legend(frameon=False, ncol=3)
    axes[1].plot(table.key, table[PRICE], color='#82449b', lw=1.6)
    axes[1].set_ylabel('NO2 mFRR Up capacity price\n[EUR/MW/h]')
    axes[2].plot(table.key, table.no2_load_mw, color='#286887', lw=1.6)
    axes[2].set_ylabel('NO2 load [MW]')
    for ax in axes:
        ax.grid(alpha=.18); ax.spines[['top', 'right']].set_visible(False)
        ax.set_xlim(start, end)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=3, tz=TZ))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y', tz=TZ))
    axes[-1].set_xlabel('Month (week beginning)')
    save(fig, 'figure_no2_hydbal_mfrr_up_timeseries_2024_2025')

    fig, ax = plt.subplots(figsize=(9, 5))
    groups = [sample.loc[sample.hydbal_state == state, PRICE].to_numpy() for state in STATES]
    boxes = ax.boxplot(groups, tick_labels=STATES, patch_artist=True, showfliers=False)
    rng = np.random.default_rng(42)
    for i, (values, color, patch) in enumerate(zip(groups, COLORS, boxes['boxes']), 1):
        patch.set_facecolor(color); patch.set_alpha(.3)
        # All observations, including outliers, appear once in the point layer.
        ax.scatter(i+rng.uniform(-.08, .08, len(values)), values, color=color, s=22, alpha=.65)
    ax.set(title='NO2 mFRR upward capacity price by hydrological state, 2024–2025',
           xlabel='Hydrological state', ylabel='NO2 mFRR Up capacity price [EUR/MW/h]')
    ax.grid(axis='y', alpha=.18); ax.spines[['top', 'right']].set_visible(False)
    save(fig, 'figure_no2_mfrr_up_by_hydbal_state_2024_2025')

    medians = sample.pivot_table(index='hydbal_state', columns='load_state', values=PRICE, aggfunc='median').reindex(index=STATES, columns=STATES)
    numbers = sample.groupby(['hydbal_state', 'load_state']).size().unstack().reindex(index=STATES, columns=STATES).fillna(0)
    fig, ax = plt.subplots(figsize=(11, 5.5))
    cmap = plt.get_cmap('YlGnBu').copy(); cmap.set_bad('#e5e5e5')
    image = ax.imshow(np.ma.masked_invalid(medians.to_numpy()), cmap=cmap, aspect='auto')
    for i in range(3):
        for j in range(3):
            value, n = medians.iloc[i, j], int(numbers.iloc[i, j])
            label = f'{value:.1f}\nn={n}' if n else 'Missing\nn=0'
            ax.text(j, i, label, ha='center', va='center',
                    color='white' if n and image.norm(value) > .6 else 'black')
    ax.set(xticks=range(3), xticklabels=STATES, yticks=range(3), yticklabels=STATES,
           xlabel='NO2 load state', ylabel='Hydrological state',
           title='Median NO2 mFRR upward capacity price by hydrological and load state, 2024–2025')
    fig.colorbar(image, ax=ax, label='Median capacity price [EUR/MW/h]')
    save(fig, 'figure_no2_mfrr_up_hydbal_load_heatmap_2024_2025')
    peak = medians.stack().idxmax()
    print('Matched:', len(sample), 'of', len(table), '; load thresholds MW:', low, high)
    print(summary.to_string(index=False))
    print('Highest median cell:', peak, medians.loc[peak], 'n=', numbers.loc[peak])
    print('Excluded year/weeks:', table.loc[~matched, ['year', 'week']].to_dict('records'))
    print('Output:', OUT)
    assert hashes == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in hashes}


if __name__ == '__main__':
    run()
