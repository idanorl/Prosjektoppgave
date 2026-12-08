"""Same four-panel figure, with aFRR CM Up; uses local data only."""
from pathlib import Path

import pandas as pd

from kraftanalyse.system_state_hydbal_2026 import END, OUT, ROOT, START, TZ, plot


def run():
    means = pd.read_csv(OUT/'system_state_hydbal_2026_weekly.csv', index_col='week_start')
    means.index = pd.to_datetime(means.index, utc=True).tz_convert(TZ)
    column = 'afrr_up_price_eur_mw'
    files = [ROOT/'Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv',
             ROOT/'Data/processed/hourly_2026/20261015T104603847132Z/combined_hourly_2026_reconciled.csv']
    data = pd.concat([pd.read_csv(p, usecols=['time_utc', column]) for p in files], ignore_index=True)
    data.index = pd.to_datetime(data.pop('time_utc'), utc=True).dt.tz_convert(TZ)
    assert not data.index.has_duplicates
    data = data.reindex(pd.date_range(START, END, freq='h', inclusive='left'))
    grouped = data[column].resample('W-MON', label='left', closed='left')
    weekly = grouped.mean()
    ends = weekly.index + pd.DateOffset(weeks=1)
    expected = pd.Series((ends.tz_convert('UTC')-weekly.index.tz_convert('UTC')).total_seconds()/3600, index=weekly.index)
    weekly = weekly.where(grouped.count()/expected >= .95).where(ends <= END)
    means = means.drop(columns='mfrr_up_price_eur_mw').assign(**{column: weekly.reindex(means.index)})
    output = Path(__file__).resolve().parent/'exports'
    output.mkdir(parents=True, exist_ok=True)
    means.to_csv(output/'system_state_afrr_2026_weekly.csv')
    plot(means, ['load_actual_no2_mw', 'da_price_no2_eur_mwh', column],
         output=output, name='system_state_afrr_2026', reserve='aFRR')


if __name__ == '__main__':
    run()
