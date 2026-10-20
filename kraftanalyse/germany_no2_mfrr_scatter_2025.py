"""One offline 2025 mFRR Up scatter; reuse existing weekly and plotting helpers."""
import hashlib
import json

import matplotlib.pyplot as plt
import pandas as pd

from .germany_no2_scatter_2025 import weeks, save, OUTPUT, NO2, META
from .germany_no2_weekly_plots import DE_CAP


def run():
    german = next(p for p in DE_CAP if p.name == 'tennet_capacity_prices_2025.csv')
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (german, NO2, META)}
    meta = json.loads(META.read_text(encoding='utf-8'))['mfrr_up_price_eur_mw']
    assert meta['product'] == 'mFRR CM Up' and meta['unit'] == 'EUR/MW per delivery hour'
    assert meta['native_resolution'] == 'PT60M'
    de = pd.read_csv(german)
    de = de[(de['product'] == 'mFRR') & (de.direction == 'Up')]
    assert de.price_unit.eq('EUR/MW/h').all() and de.control_area_eic.eq('10YDE-EON------1').all()
    assert de.business_type.eq('B95').all()
    de = de.rename(columns={'delivery_start_utc': 'start', 'delivery_end_utc': 'end', 'price': 'value'})
    no = pd.read_csv(NO2, usecols=['time_utc', 'mfrr_up_price_eur_mw'])
    no['start'] = pd.to_datetime(no.time_utc, utc=True)
    no['end'] = no.start + pd.Timedelta('1h')
    no = no.rename(columns={'mfrr_up_price_eur_mw': 'value'})
    x, y = weeks(de[['start', 'end', 'value']]), weeks(no[['start', 'end', 'value']])
    assert x.index.equals(y.index)
    paired = pd.concat([x.rename('german'), y.rename('no2')], axis=1).dropna()
    x, y = paired.german, paired.no2
    row = dict(relationship='DE_TenneT_mFRR_Up_vs_NO2_mFRR_Up', period=2025,
               n_observations=len(paired), pearson_r=x.corr(y), spearman_rho=x.rank().corr(y.rank()))
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(x, y, color='#286887', alpha=.8, s=30)
    ax.set(title='German versus NO2 mFRR upward capacity prices, 2025',
           xlabel='German mFRR Up capacity price [EUR/MW/h]',
           ylabel='NO2 mFRR Up capacity price [EUR/MW/h]')
    ax.text(.03, .97, f"Pearson r = {row['pearson_r']:.3f} | Spearman ρ = {row['spearman_rho']:.3f}",
            transform=ax.transAxes, va='top', fontsize=10,
            bbox=dict(facecolor='white', edgecolor='none', alpha=.85))
    ax.grid(alpha=.18); ax.spines[['top', 'right']].set_visible(False)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    save(fig, 'figure_de_mfrr_up_vs_no2_mfrr_up_2025')
    path = OUTPUT/'correlations_de_da_no2_2025.csv'
    result = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=row)
    result = result[~((result.relationship == row['relationship']) & (result.period == 2025))]
    pd.concat([result, pd.DataFrame([row])], ignore_index=True).to_csv(path, index=False)
    assert hashes == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in hashes}
    print(row)


if __name__ == '__main__':
    run()
