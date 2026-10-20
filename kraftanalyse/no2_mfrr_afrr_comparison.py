"""Offline comparison of existing observed weekly NO2 capacity prices.

Run: python -m kraftanalyse.no2_mfrr_afrr_comparison
Weekly input is produced by high_reserve_price_events: complete Monday weeks,
>=95% hourly coverage, equal one-hour duration weights, no interpolation.
Calendar year is assigned from the local week-start date (not ISO week-year).
"""
import hashlib
import json
from io import BytesIO
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
from .high_reserve_price_events import OUT, START, END, TZ
from .config import ROOT

SOURCE = OUT/'weekly_high_reserve_price_master_2024_2026.csv'


def save(fig, name):
    fig.tight_layout()
    for ext in ('png', 'pdf'):
        buf = BytesIO()
        fig.savefig(buf, format=ext, dpi=220, bbox_inches='tight')
        temp = OUT/f'.comparison.{ext}.tmp'
        temp.write_bytes(buf.getvalue())
        temp.replace(OUT/f'{name}.{ext}')
    plt.close(fig)


def style(ax):
    ax.grid(alpha=.18)
    ax.spines[['top', 'right']].set_visible(False)


def run():
    original = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    meta = json.loads((ROOT/'outputs/hourly_2024_2025/tables/column_sources.json').read_text())
    frame = pd.read_csv(SOURCE)
    frame.index = pd.to_datetime(frame.pop('week_start'), utc=True).dt.tz_convert(TZ)
    assert frame.index.is_unique and frame.index.is_monotonic_increasing
    assert (frame.index.dayofweek == 0).all()
    assert (frame.index >= START).all() and ((frame.index + pd.DateOffset(weeks=1)) <= END).all()
    results = []
    for direction, word in [('Up', 'upward'), ('Down', 'downward')]:
        cols = [f'{p}_{direction.lower()}_price' for p in ('mfrr', 'afrr')]
        for p, label in [('mfrr', 'mFRR'), ('afrr', 'aFRR')]:
            info = meta[f'{p}_{direction.lower()}_price_eur_mw']
            assert info['area'] == 'NO2' and info['product'] == f'{label} CM {direction}'
            assert info['unit'] == 'EUR/MW per delivery hour'
        paired = frame[cols].dropna().copy()
        paired.insert(0, 'year', paired.index.year)
        paired.index.name = 'week_start'
        paired.to_csv(OUT/f'paired_no2_mfrr_afrr_{direction.lower()}_2024_2026.csv')
        subsets = [('2024_2026_all', paired)] + [(str(y) if y != 2026 else '2026_partial', paired[paired.year.eq(y)]) for y in (2024, 2025, 2026)]
        rows = []
        for period, sub in subsets:
            x, y = sub[cols[1]], sub[cols[0]]
            rows.append(dict(direction=direction, period=period, pearson_r=x.corr(y), spearman_rho=x.rank().corr(y.rank()), n=len(sub)))
        results.extend(rows)
        fig, ax = plt.subplots(figsize=(12, 4.6))
        # Interpolate interior gaps only in this temporary plotting copy.
        # Paired observations, CSVs and correlations remain unchanged.
        display = paired[cols].reindex(frame.index).interpolate(method='time', limit_area='inside')
        for col, label, color in zip(cols, ('mFRR', 'aFRR'), ('#286887', '#b56838')):
            ax.plot(display.index, display[col], label=f'{label} {direction}', color=color, lw=1.6)
        ax.set(title=f'NO2 mFRR and aFRR {word} capacity prices, 2024–2026', ylabel='Capacity price [EUR/MW/h]', xlim=(START, END))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3, tz=TZ))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y', tz=TZ))
        ax.legend(); style(ax)
        save(fig, f'figure_no2_mfrr_afrr_{direction.lower()}_timeseries_2024_2026')
        fig, ax = plt.subplots(figsize=(9, 6))
        for year, color, row in zip((2024, 2025, 2026), ('#286887', '#b56838', '#239b76'), rows[1:]):
            sub = paired[paired.year.eq(year)]
            label = f"{year}: r = {row['pearson_r']:.3f}, ρ = {row['spearman_rho']:.3f}, n = {row['n']}"
            ax.scatter(sub[cols[1]], sub[cols[0]], color=color, alpha=.8, s=34, label=label)
        full = rows[0]
        ax.text(.03, .97, f"All: Pearson r = {full['pearson_r']:.3f} | Spearman ρ = {full['spearman_rho']:.3f} | n = {full['n']}", transform=ax.transAxes, va='top', fontsize=10, bbox=dict(facecolor='white', edgecolor='none', alpha=.9))
        ax.legend(loc='upper left', bbox_to_anchor=(0, .91), fontsize=9)
        ax.set(title=f'NO2 mFRR versus aFRR {word} capacity prices, 2024–2026', xlabel=f'NO2 aFRR {direction} capacity price [EUR/MW/h]', ylabel=f'NO2 mFRR {direction} capacity price [EUR/MW/h]')
        ax.margins(y=.35); style(ax)
        save(fig, f'figure_no2_mfrr_afrr_{direction.lower()}_scatter_2024_2026')
        print(direction, 'unpaired weeks:', frame.index[frame[cols].isna().any(axis=1)].strftime('%Y-%m-%d').tolist())
    pd.DataFrame(results).to_csv(OUT/'correlations_no2_mfrr_afrr_2024_2026.csv', index=False)
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == original
    print(pd.DataFrame(results).to_string(index=False))


if __name__ == '__main__':
    run()
