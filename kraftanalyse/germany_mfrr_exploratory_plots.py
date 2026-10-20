"""Three offline mFRR Up figures; existing source datasets remain unchanged."""
import hashlib
import json
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd

from .config import ROOT
from .germany_no2_weekly_plots import DE_CAP, OUTPUT, START, END, TZ, weekly

VOLUME = ROOT/'Data/processed/germany/capacity_volumes_2024_2025/20261018T120000000000Z/germany_capacity_volumes_2024_2025.csv'
SYSTEM = ROOT/'Data/processed/germany/load_generation_2024_2025/20261018T162423053264Z/germany_load_generation_2024_2025.csv'
YEAR_START = pd.Timestamp('2025-01-01', tz=TZ)
PRICE_LABEL = 'mFRR Up capacity price (TenneT)\n[EUR/MW/h]'
COLORS = dict(price='#286887', volume='#b56838', wind='#38917b', solar='#c79932', load='#80649c')


def plot_series(ax, dates, observed, color, label=None):
    # Only isolated, bracketed missing weeks are filled in a temporary display copy.
    isolated = observed.isna() & observed.shift(1).notna() & observed.shift(-1).notna()
    display = observed.copy()
    display.loc[isolated] = observed.interpolate(limit_area='inside').loc[isolated]
    ax.plot(dates, display, color=color, label=label, linewidth=1.6)
    return int(isolated.sum())


def format_time(axes, start):
    for ax in axes:
        ax.grid(alpha=.18)
        ax.spines[['top', 'right']].set_visible(False)
        ax.set_xlim(start, END)
    axes[-1].set_xlabel('Month')
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=3 if start == START else 1, tz=ZoneInfo(TZ)))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y' if start == START else '%b', tz=ZoneInfo(TZ)))


def save(fig, name):
    fig.tight_layout()
    for extension in ('png', 'pdf'):
        fig.savefig(OUTPUT/f'{name}.{extension}', dpi=220, bbox_inches='tight')
    plt.close(fig)


def run():
    paths = [*DE_CAP, VOLUME, SYSTEM, VOLUME.with_name('metadata.json'), SYSTEM.with_name('metadata.json')]
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    price = pd.concat([pd.read_csv(p) for p in DE_CAP], ignore_index=True)
    price = price[(price['product'] == 'mFRR') & (price.direction == 'Up')].copy()
    assert price.price_unit.eq('EUR/MW/h').all()
    assert price.control_area_eic.eq('10YDE-EON------1').all()
    assert price.business_type.eq('B95').all() and price.price_category.eq('A06').all()
    price = price.rename(columns={'delivery_start_utc': 'start', 'delivery_end_utc': 'end', 'price': 'value'})
    volume = pd.read_csv(VOLUME)
    volume = volume[(volume.reserve_product == 'mFRR') & (volume.direction == 'Up')]
    volume = volume.rename(columns={'interval_start': 'start', 'interval_end': 'end', 'procured_capacity_mw': 'value'})
    system = pd.read_csv(SYSTEM)
    metadata = json.loads(SYSTEM.with_name('metadata.json').read_text(encoding='utf-8'))
    assert metadata['unit'] == 'MW' and metadata['domain'] == '10Y1001A1001A83F'
    assert json.loads(VOLUME.with_name('metadata.json').read_text(encoding='utf-8'))['unit'] == 'MW'
    system['interval_start'] = pd.to_datetime(system.interval_start, utc=True)
    system['interval_end'] = pd.to_datetime(system.interval_end, utc=True)
    system = system[(system.interval_start >= YEAR_START.tz_convert('UTC')) & (system.interval_end <= END.tz_convert('UTC'))]
    assert system.interval_start.min() == YEAR_START.tz_convert('UTC')
    assert system.interval_end.max() == END.tz_convert('UTC')

    price_weeks, volume_weeks = weekly(price), weekly(volume)
    assert price_weeks.week_start_local.equals(volume_weeks.week_start_local)
    overview = price_weeks[['week_start_local', 'week_end_local']].copy()
    overview['mfrr_up_price_eur_mw_h'] = price_weeks.weekly_price
    overview['procured_capacity_mw'] = volume_weeks.weekly_price
    for name, w in [('price', price_weeks), ('volume', volume_weeks)]:
        overview[name+'_coverage_fraction'] = w.coverage_fraction
    annual_price = weekly(price, start=YEAR_START)
    analytical = annual_price[['week_start_local', 'week_end_local']].copy()
    analytical['mfrr_up_price_eur_mw_h'] = annual_price.weekly_price
    analytical['price_coverage_fraction'] = annual_price.coverage_fraction
    for column in ('wind_total_mw', 'solar_mw', 'actual_load_mw', 'residual_load_mw'):
        source = system[['interval_start', 'interval_end', column]].rename(
            columns={'interval_start': 'start', 'interval_end': 'end', column: 'value'})
        w = weekly(source, start=YEAR_START)
        assert w.week_start_local.equals(analytical.week_start_local)
        analytical[column] = w.weekly_price
        analytical[column+'_coverage_fraction'] = w.coverage_fraction
    OUTPUT.mkdir(parents=True, exist_ok=True)
    overview.to_csv(OUTPUT/'weekly_germany_mfrr_up_price_volume_2024_2025.csv', index=False)
    analytical.to_csv(OUTPUT/'weekly_germany_mfrr_up_system_conditions_2025.csv', index=False)
    dates = pd.to_datetime(overview.week_start_local, utc=True).dt.tz_convert(TZ)
    fig, axes = plt.subplots(2, 1, sharex=True, figsize=(12, 6.5))
    fig.suptitle('German mFRR upward capacity price and procured volume, 2024–2025')
    plot_series(axes[0], dates, overview.mfrr_up_price_eur_mw_h, COLORS['price'])
    filled = plot_series(axes[1], dates, overview.procured_capacity_mw, COLORS['volume'])
    axes[0].set_ylabel(PRICE_LABEL)
    axes[1].set_ylabel('Procured capacity\n[MW]')
    format_time(axes, START)
    save(fig, 'figure_germany_mfrr_up_price_volume_2024_2025')

    dates = pd.to_datetime(analytical.week_start_local, utc=True).dt.tz_convert(TZ)
    fig, axes = plt.subplots(3, 1, sharex=True, figsize=(12, 8.5))
    fig.suptitle('German mFRR upward capacity price and system conditions, 2025')
    plot_series(axes[0], dates, analytical.mfrr_up_price_eur_mw_h, COLORS['price'])
    plot_series(axes[1], dates, analytical.wind_total_mw, COLORS['wind'], 'Total wind generation')
    plot_series(axes[1], dates, analytical.solar_mw, COLORS['solar'], 'Solar generation')
    plot_series(axes[2], dates, analytical.actual_load_mw, COLORS['load'])
    axes[0].set_ylabel(PRICE_LABEL)
    axes[1].set_ylabel('Generation\n[MW]'); axes[1].legend(frameon=False)
    axes[2].set_ylabel('Actual load\n[MW]')
    format_time(axes, YEAR_START)
    save(fig, 'figure_germany_mfrr_up_system_conditions_2025')

    paired = analytical[['residual_load_mw', 'mfrr_up_price_eur_mw_h']].dropna()
    x, y = paired.residual_load_mw, paired.mfrr_up_price_eur_mw_h
    # Spearman is Pearson on ranks; average ranks handle ties without SciPy.
    results = pd.DataFrame([dict(year=2025, n=len(paired), pearson=x.corr(y), spearman=x.rank().corr(y.rank()))])
    results.to_csv(OUTPUT/'germany_mfrr_up_residual_load_correlations_2025.csv', index=False)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(x, y, color=COLORS['price'], alpha=.8, s=30)
    ax.set(title='German mFRR upward capacity price versus residual load, 2025',
           xlabel='German residual load [MW]', ylabel=PRICE_LABEL)
    ax.text(.03, .97, f"Pearson r = {results.pearson.iloc[0]:.3f} | Spearman ρ = {results.spearman.iloc[0]:.3f}",
            transform=ax.transAxes, va='top', fontsize=10,
            bbox=dict(facecolor='white', edgecolor='none', alpha=.85))
    ax.grid(alpha=.18); ax.spines[['top', 'right']].set_visible(False)
    save(fig, 'figure_germany_mfrr_up_vs_residual_load_2025')
    assert hashes == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    print(results.to_string(index=False))
    print(f'Price/volume complete weeks: {price_weeks.full_week.sum()}/{volume_weeks.full_week.sum()}; volume display-only gaps filled: {filled}')
    print('2025 uses full Monday–Monday weeks only; partial calendar edges excluded. Output:', OUTPUT)


if __name__ == '__main__':
    run()
