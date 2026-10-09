"""Descriptive weekly comparison. Run: python -m kraftanalyse.system_state.

Reads existing observations and reservoir references; writes only system_state outputs.
"""
import hashlib
import json

import numpy as np
import pandas as pd

from .config import ROOT
from .hourly_data import PROCESSED, TZ
from .hourly_plots import BLUE, ORANGE, mdates, paired_statistics, plt

OUT = ROOT / "outputs/system_state"
VARIABLES = {
    "load": "load_actual_no2_mw",
    "day_ahead": "da_price_no2_eur_mwh",
    "reserve": "mfrr_up_price_eur_mw",
}
PAIRS = [("load", "reserve"), ("deviation", "reserve"),
         ("day_ahead", "reserve"), ("load", "day_ahead"),
         ("deviation", "day_ahead")]
LABELS = {
    "load": "NO2 actual load [MW]",
    "day_ahead": "NO2 day-ahead price [EUR/MWh]",
    "deviation": "Reservoir deviation from historical median [pp]",
    "reserve": "mFRR CM Up capacity price [EUR/MW]",
}
COLORS = dict(load=BLUE, day_ahead=ORANGE, deviation="#239b76", reserve="#82449b")


def correlations(frame, period, minimum=3):
    rows = []
    for x, y in PAIRS:
        _, stats = paired_statistics(frame[x], frame[y])
        sufficient = stats["n"] >= minimum
        if not sufficient:
            stats.update(pearson_r=np.nan, spearman_rho=np.nan)
        rows.append(dict(period=period, x=x, y=y, **stats,
                         sufficient_observations=sufficient))
    return rows


def plot(weekly, keys, name, title):
    fig, axes = plt.subplots(len(keys), 1, figsize=(14, 2.5*len(keys)), sharex=True)
    for letter, ax, key in zip("ABCD", axes, keys):
        observed = weekly[key]
        ax.plot(weekly.index, observed, color=COLORS[key], lw=1.7)
        # Only isolated missing weeks bounded by observations receive a dashed bridge.
        for i in np.flatnonzero(weekly[key+"_interpolated"].to_numpy()):
            ax.plot(weekly.index[i-1:i+2], weekly[key+"_display"].iloc[i-1:i+2],
                    color=COLORS[key], lw=1.7, ls="--")
        ax.set_title(f"({letter}) {LABELS[key]}", loc="left", fontsize=11)
        if key == "deviation":
            ax.axhline(0, color="gray", lw=.8, ls="--")
        ax.axvline(pd.Timestamp("2025-01-01", tz=TZ), color="gray", lw=.8, ls=":")
        ax.grid(alpha=.18)
        ax.spines[["top", "right"]].set_visible(False)
    axes[-1].set_xlim(pd.Timestamp("2024-02-12", tz=TZ), pd.Timestamp("2026-01-01", tz=TZ))
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=2, tz=TZ))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y", tz=TZ))
    axes[-1].set_xlabel("Month (week beginning)")
    fig.suptitle(title, fontsize=14)
    fig.text(.5, .018, "Sources: ENTSO-E and NVE. Dashed bridges: isolated missing weeks, display only.",
             ha="center", fontsize=9)
    fig.tight_layout(rect=(0, .04, 1, .96))
    for extension in ("png", "pdf"):
        fig.savefig(OUT / f"{name}.{extension}", dpi=180)
    plt.close(fig)


def run():
    start = pd.Timestamp("2024-02-12", tz=TZ)
    stop = pd.Timestamp("2026-01-01", tz=TZ)
    hourly_file = PROCESSED / "combined_hourly_2024_2025.csv"
    sources = [hourly_file] + [ROOT / f"outputs/reservoir_state/nve_prepared_{year}.csv"
                              for year in (2024, 2025)]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    hourly = pd.read_csv(hourly_file, index_col="time_utc", usecols=["time_utc", *VARIABLES.values()])
    hourly.index = pd.to_datetime(hourly.index, utc=True).tz_convert(TZ)
    if hourly.index.has_duplicates:
        raise ValueError("Duplicate hourly timestamps")
    hourly = hourly.sort_index().loc[lambda x: (x.index >= start) & (x.index < stop)]
    if np.isinf(hourly.to_numpy()).any():
        raise ValueError("Non-finite source observations")
    records = []
    for begin in pd.date_range(start, stop, freq="W-MON", inclusive="left"):
        end = begin + pd.DateOffset(weeks=1)
        hours = pd.date_range(begin, end, freq="h", inclusive="left")
        values = hourly.reindex(hours)
        row = dict(week_start=begin, expected_hours=len(hours), complete_calendar_week=end <= stop,
                   year=begin.isocalendar().year, week=begin.isocalendar().week)
        for key, column in VARIABLES.items():
            count = int(values[column].count())
            row[key+"_hours"] = count
            row[key+"_coverage"] = count / len(hours)
            row[key] = values[column].mean() if count/len(hours) >= .95 and end <= stop else np.nan
        records.append(row)
    weekly = pd.DataFrame(records).set_index("week_start")
    references = pd.concat([pd.read_csv(p).assign(year=year).set_index(["year", "week"])
                            for year, p in zip((2024, 2025), sources[1:])])
    if references.index.has_duplicates:
        raise ValueError("Duplicate reservoir year/week")
    for column in ("reservoir_filling_pct", "historical_median_pct", "reservoir_anomaly_pp"):
        weekly[column] = [references[column].get((row.year, row.week), np.nan)
                          for row in weekly.itertuples()]
    # Reuse the existing derived reference, as explicitly approved by the user.
    weekly["deviation"] = weekly.reservoir_anomaly_pp.where(weekly.complete_calendar_week)
    assert np.allclose(weekly.deviation.dropna(),
                       (weekly.reservoir_filling_pct-weekly.historical_median_pct).dropna())
    for key in LABELS:
        values = weekly[key]
        flags = values.isna() & values.shift(1).notna() & values.shift(-1).notna()
        weekly[key+"_interpolated"] = flags
        weekly[key+"_display"] = values.where(~flags, values.interpolate(method="time", limit_area="inside"))
        assert weekly.loc[values.notna(), key+"_display"].equals(values.dropna())
    # ISO year matches the NVE reference year. Thursday assigns boundary weeks to seasons.
    months = (weekly.index + pd.DateOffset(days=3)).month
    weekly["season"] = ["DJF" if m in (12, 1, 2) else "MAM" if m <= 5 else "JJA" if m <= 8 else "SON" for m in months]
    results = correlations(weekly, "2024–2025")
    seasonal = []
    for year in (2024, 2025):
        part = weekly.loc[weekly.year.eq(year)]
        results += correlations(part, str(year))
        for season in ("DJF", "MAM", "JJA", "SON"):
            seasonal += [dict(season=season, **r) for r in
                         correlations(part.loc[part.season.eq(season)], str(year), minimum=6)]
    OUT.mkdir(parents=True, exist_ok=True)
    weekly.to_csv(OUT / "no2_system_state_weekly_qa.csv")
    pd.DataFrame(results).to_csv(OUT / "no2_system_state_correlations.csv", index=False)
    pd.DataFrame(seasonal).to_csv(OUT / "no2_system_state_seasonal_correlations.csv", index=False)
    qa = dict(sources=hashes, hourly_columns=VARIABLES,
              reservoir_columns=["week", "reservoir_filling_pct", "historical_median_pct", "reservoir_anomaly_pp"],
              calendar="ISO Monday–Sunday Europe/Oslo; full weeks; 167/168/169 hours; >=95% original coverage",
              year_and_season="ISO year; season assigned by Thursday; DJF groups Jan/Feb/Dec within each ISO year",
              reference="Existing reconstructed NVE references: 2004–2023 for 2024; 2005–2024 for 2025. Not NVE-supplied median columns.",
              interpretation="Retrospective week-end reservoir snapshot paired with same-week hourly means; not a forecast",
              incomplete_boundary_weeks=[str(t.date()) for t in weekly.index[~weekly.complete_calendar_week]],
              statistics="Pairwise complete observed weekly values only. Display interpolation never used. Seasonal minimum n=6; descriptive only.",
              variables={})
    for key in LABELS:
        observed = hourly[VARIABLES[key]].dropna() if key in VARIABLES else weekly[key].dropna()
        qa["variables"][key] = dict(first_observation=str(observed.index.min()), last_observation=str(observed.index.max()),
            observation_time="hour start" if key in VARIABLES else "week start (reservoir snapshot at week end)",
            valid_weekly=int(weekly[key].count()),
            below_coverage=[str(t.date()) for t in weekly.index[weekly[key+"_coverage"].lt(.95)]] if key in VARIABLES else [],
            interpolated_weeks=[str(t.date()) for t in weekly.index[weekly[key+"_interpolated"]]])
    (OUT / "qa.json").write_text(json.dumps(qa, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(qa, indent=2, ensure_ascii=False))
    print(pd.DataFrame(results).to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    plot(weekly, ["load", "deviation", "reserve"], "no2_system_state_mfrr_up_2024_2025",
         "System conditions and mFRR CM Up capacity price in NO2, 2024–2025")
    plot(weekly, ["load", "day_ahead", "deviation", "reserve"], "no2_system_state_da_mfrr_up_2024_2025",
         "System conditions, energy price and mFRR CM Up capacity price in NO2, 2024–2025")
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == hashes[str(p)] for p in sources)
    print("Source hashes unchanged. Outputs:", OUT)


if __name__ == "__main__":
    run()
