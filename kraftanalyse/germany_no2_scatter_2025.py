"""Two 2025 scatter figures from existing processed prices; no interpolation."""
import hashlib
from io import BytesIO
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

from .config import ROOT
from .germany_no2_weekly_plots import NO2, DE_DA, META, OUTPUT, TZ, weekly

START = pd.Timestamp('2025-01-01', tz=TZ)
END = pd.Timestamp('2026-01-01', tz=TZ)
SDAC = ROOT/'Data/raw/germany/entsoe/20261015T134701878104Z/snapshot.json'


def weeks(frame):
    frame = frame.copy()
    for col in ('start', 'end'):
        frame[col] = pd.to_datetime(frame[col], utc=True)
    frame = frame[(frame.start >= START.tz_convert('UTC')) & (frame.end <= END.tz_convert('UTC'))]
    w = weekly(frame, start=START, end=END)
    # The shared helper requires full Monday–Monday coverage, including DST.
    return w.set_index('week_start_local').weekly_price


def save(fig, name):
    fig.tight_layout()
    for ext in ('png', 'pdf'):
        buffer = BytesIO()
        fig.savefig(buffer, format=ext, dpi=220, bbox_inches='tight')
        temporary = OUTPUT/f'.scatter_export.{ext}.tmp'
        temporary.write_bytes(buffer.getvalue())
        temporary.replace(OUTPUT/f'{name}.{ext}')
    plt.close(fig)


def run():
    paths = [NO2, DE_DA, META, SDAC]
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    meta = json.loads(META.read_text(encoding='utf-8'))
    sdac = json.loads(SDAC.read_text(encoding='utf-8'))
    assert sdac['sequence'] == 1 and sdac['auction'] == 'SDAC'
    assert sdac['area_eic'] == '10Y1001A1001A82H'
    columns = ['da_price_no2_eur_mwh', 'mfrr_up_price_eur_mw', 'mfrr_down_price_eur_mw']
    assert meta[columns[0]]['unit'] == 'EUR/MWh'
    for column, direction in zip(columns[1:], ('Up', 'Down')):
        assert meta[column]['unit'] == 'EUR/MW per delivery hour'
        assert meta[column]['product'] == 'mFRR CM '+direction
        assert meta[column]['native_resolution'] == 'PT60M'
    no2 = pd.read_csv(NO2, usecols=['time_utc', *columns])
    no2['start'] = pd.to_datetime(no2.time_utc, utc=True)
    no2['end'] = no2.start + pd.Timedelta('1h')
    de = pd.read_csv(DE_DA)
    assert de.unit.eq('EUR/MWh').all() and de.area_eic.eq(sdac['area_eic']).all()
    de = de.rename(columns={'delivery_start_utc': 'start', 'delivery_end_utc': 'end', 'price_eur_mwh': 'value'})
    x = weeks(de[['start', 'end', 'value']]).rename('de_da')
    results = []
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fig1, ax1 = plt.subplots(figsize=(8, 5))
    fig2, axes = plt.subplots(1, 2, figsize=(12, 5))
    fig2.suptitle('German day-ahead price versus NO2 mFRR capacity prices, 2025')
    for column, relationship, ax, title, ylabel in zip(columns,
        ['DE_LU_DA_vs_NO2_DA', 'DE_LU_DA_vs_NO2_mFRR_Up', 'DE_LU_DA_vs_NO2_mFRR_Down'],
        [ax1, *axes], ['NO2 versus German day-ahead electricity prices, 2025', 'mFRR Up', 'mFRR Down'],
        ['NO2 day-ahead price [EUR/MWh]', 'NO2 mFRR Up capacity price [EUR/MW/h]', 'NO2 mFRR Down capacity price [EUR/MW/h]']):
        y = weeks(no2[['start', 'end', column]].rename(columns={column: 'value'})).rename('no2_price')
        assert x.index.equals(y.index)
        paired = pd.concat([x, y], axis=1).dropna()
        a, b = paired.de_da, paired.no2_price
        results.append(dict(relationship=relationship, period=2025, n_observations=len(paired),
                            pearson_r=a.corr(b), spearman_rho=a.rank().corr(b.rank())))
        ax.scatter(a, b, color='#286887', alpha=.8, s=30)
        ax.set(title=title, xlabel='DE-LU day-ahead price [EUR/MWh]', ylabel=ylabel)
        ax.text(.03, .97,
                f"Pearson r = {results[-1]['pearson_r']:.3f} | Spearman ρ = {results[-1]['spearman_rho']:.3f}",
                transform=ax.transAxes, va='top', fontsize=10,
                bbox=dict(facecolor='white', edgecolor='none', alpha=.85))
        ax.grid(alpha=.18); ax.spines[['top', 'right']].set_visible(False)
    save(fig1, 'figure_de_da_vs_no2_da_2025')
    save(fig2, 'figure_de_da_vs_no2_mfrr_up_down_2025')
    result = pd.DataFrame(results)
    result.to_csv(OUTPUT/'correlations_de_da_no2_2025.csv', index=False)
    assert hashes == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    print(result.to_string(index=False))
    print('Complete DE-LU weeks:', x.notna().sum())
    print('Output:', OUTPUT)


if __name__ == '__main__':
    run()
