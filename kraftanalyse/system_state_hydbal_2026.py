"""Four weekly NO2 panels through 14 October 2026; preserve existing outputs."""
from io import BytesIO
import pandas as pd
from .config import ROOT
from .fetch import fetch_one
from .intervals import aggregate, clean_intervals
from .process_local_sources_2025 import nve_frame
from .system_state import plt, mdates, TZ

OUT = ROOT/'outputs/analysis_2024_2026'
START = pd.Timestamp('2024-01-01', tz=TZ)
END = pd.Timestamp('2026-10-15', tz=TZ)


def run():
    columns = ['load_actual_no2_mw', 'da_price_no2_eur_mwh', 'mfrr_up_price_eur_mw']
    old = pd.read_csv(ROOT/'Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv', usecols=['time_utc', *columns])
    recent = pd.read_csv(ROOT/'Data/processed/hourly_2026/20261015T104603847132Z/combined_hourly_2026.csv', usecols=['time_utc', *columns[1:]])
    data = pd.concat([old, recent], ignore_index=True).set_index('time_utc')
    data.index = pd.to_datetime(data.index, utc=True).tz_convert(TZ)
    assert not data.index.has_duplicates
    data = data.reindex(pd.date_range(START, END, freq='h', inclusive='left'))
    native = pd.read_csv(ROOT/'Data/interim/NO_2_2025-09-06_2026-09-06_1h/load_actual_MW.csv')
    native = clean_intervals(native)
    left = native.end.max()
    spec = dict(product='load_actual', method='query_load', args=['NO_2'], kwargs={},
                column='load_actual_no2_mw', unit='MW', basis='actual', expected_domain='10YNO-2--------T')
    cfg = dict(area='NO_2', raw_root=ROOT/'Data/raw/analysis_2024_2026/load_extension_to_20261014',
               start_ts=left, end_ts=END.tz_convert('UTC'), chunk_days=14, allow_legacy=False)
    _, extension, manifest = fetch_one(cfg, spec)
    if any(r['status'] in ('http_error', 'network_error', 'validation_error') for r in manifest):
        raise ValueError('Load extension failed; resume to reuse already saved raw data.')
    native = clean_intervals(pd.concat([native, extension], ignore_index=True))
    begin2026 = pd.Timestamp('2026-01-01', tz=TZ)
    load = aggregate(native, begin2026.tz_convert('UTC'), END.tz_convert('UTC'))
    data.loc[data.index >= begin2026, columns[0]] = load.to_numpy()
    grouping = dict(rule='W-MON', label='left', closed='left')
    means, counts = data.resample(**grouping).mean(), data.resample(**grouping).count()
    ends = means.index + pd.DateOffset(weeks=1)
    expected = pd.Series((ends.tz_convert('UTC')-means.index.tz_convert('UTC')).total_seconds()/3600, index=means.index)
    means = means.where(counts.div(expected, axis=0) >= .95)
    means = means.loc[ends <= END].copy()
    raw = pd.read_excel(ROOT/'Data/raw/nve/hydrologiske_data.xlsx', sheet_name='Export')
    hydro = pd.concat([nve_frame(raw, year=y) for y in (2024, 2025, 2026)], ignore_index=True)
    hydro.index = pd.to_datetime(hydro.week_start_utc, utc=True).dt.tz_convert(TZ)
    means['hydbal_gwh'] = hydro.hydrological_balance_gwh.reindex(means.index)
    OUT.mkdir(parents=True, exist_ok=True)
    means.index.name = 'week_start'
    means.to_csv(OUT/'system_state_hydbal_2026_weekly.csv')
    plot(means, columns)


def plot(means, columns, output=OUT, name='system_state_hydbal_2026', reserve='mFRR',
         sources='Sources: ENTSO-E and NVE.'):
    output.mkdir(parents=True, exist_ok=True)
    panels = [(columns[0], 'NO2 actual load [MW]', '#286887'),
              (columns[1], 'NO2 day-ahead price [EUR/MWh]', '#b56838'),
              ('hydbal_gwh', 'NO2 hydrological balance [GWh]', '#239b76'),
              (columns[2], f'{reserve} CM Up capacity price [EUR/MW/h]', '#82449b')]
    fig, axes = plt.subplots(4, 1, sharex=True, figsize=(14, 10))
    for letter, ax, (column, label, color) in zip('ABCD', axes, panels):
        observed = means[column]
        # Temporary display values only; never extrapolate outside observations.
        display = observed.interpolate(method='time', limit_area='inside')
        ax.plot(means.index, display, color=color, lw=1.7)
        ax.set_title(f'({letter}) {label}', loc='left', fontsize=11)
        if column == 'hydbal_gwh':
            ax.axhline(0, color='gray', lw=.8, ls='--')
            ax.set_ylim(top=max(5500, ax.get_ylim()[1]))
            ax.set_yticks([-10000, -5000, 0, 5000])
        for year in (2025, 2026): ax.axvline(pd.Timestamp(f'{year}-01-01', tz=TZ), color='gray', lw=.8, ls=':')
        ax.grid(alpha=.18); ax.spines[['top', 'right']].set_visible(False)
        ax.set_xlim(START, END)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=3, tz=TZ))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y', tz=TZ))
    if name == 'system_state_hydbal_2026':
        fig.tight_layout()
    else:
        axes[-1].set_xlabel('Month (week beginning)')
        fig.suptitle(f'System conditions, energy price and {reserve} CM Up capacity price in NO2, 2024–2026', fontsize=14)
        fig.text(.5, .012, sources, ha='center', fontsize=9)
        fig.tight_layout(rect=(0, .03, 1, .97))
    for ext in ('png', 'pdf'):
        buffer = BytesIO(); fig.savefig(buffer, format=ext, dpi=200)
        temporary = output/f'.export.{ext}.tmp'; temporary.write_bytes(buffer.getvalue())
        temporary.replace(output/f'{name}.{ext}')
    plt.close(fig)
    print('Valid weekly values:', means.count().to_dict())
    print('Last complete week:', means.index.max(), '; output:', output)


if __name__ == '__main__':
    run()
