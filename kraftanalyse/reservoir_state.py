"""Reservoir-state analysis. Run: python -m kraftanalyse.reservoir_state."""
from datetime import date
import hashlib
import pandas as pd
import numpy as np
from .config import ROOT
from .hourly_data import PROCESSED, TZ
from .hourly_plots import plt, mdates, paired_statistics, BLUE, ORANGE
from .fetch import json_write

OUT = ROOT / "outputs/reservoir_state"


def run(year=2025):
    if year not in (2024, 2025):
        raise ValueError("Supported years: 2024, 2025")
    OUT.mkdir(parents=True, exist_ok=True)
    source = next((ROOT / "Data/raw/nve").glob("Fyllingsgrad*.xlsx"))
    raw = pd.read_excel(source, sheet_name="Export")
    data = raw.loc[pd.to_numeric(raw["År"], errors="coerce").notna()].copy()
    data["År"] = data["År"].astype(int)
    data["Uke"] = data["Uke"].astype(int)
    data = data.loc[data["Område"].eq("NO2")]
    if data.duplicated(["År", "Uke"]).any():
        raise ValueError("Duplicate NVE year/week.")
    assert data.Fyllingsgrad.between(0, 1).all()
    # Validate all week numbers and the presence of ISO week 53 across history.
    for historical_year, part in data.groupby("År"):
        for week in part.Uke:
            date.fromisocalendar(int(historical_year), int(week), 1)
        if historical_year < 2026:
            assert part.Uke.max() == date(int(historical_year), 12, 28).isocalendar().week
    data["pct"] = data.Fyllingsgrad * 100
    reference = data.loc[data["År"].between(year-20, year-1)].groupby("Uke").pct.agg(
        historical_median_pct="median", historical_min_pct="min", historical_max_pct="max", reference_n="count")
    nve = data.loc[data["År"].eq(year), ["Uke", "pct"]].rename(columns={"Uke":"week", "pct":"reservoir_filling_pct"}).set_index("week").sort_index()
    nve = nve.join(reference)
    assert nve.reference_n.eq(20).all()
    nve["reservoir_anomaly_pp"] = nve.reservoir_filling_pct-nve.historical_median_pct
    nve["reservoir_scarcity_pp"] = -nve.reservoir_anomaly_pp
    nve.to_csv(OUT / f"nve_prepared_{year}.csv")
    reference.to_csv(OUT / f"nve_reference_{year-20}_{year-1}.csv")
    table = pd.read_csv(PROCESSED / "combined_hourly_2024_2025.csv", index_col="time_utc")
    table.index = pd.to_datetime(table.index, utc=True)
    if table.index.has_duplicates:
        raise ValueError("Duplicate processed timestamps.")
    price = table.mfrr_up_price_eur_mw.replace([np.inf,-np.inf],np.nan)
    own_year = price.loc[price.index.tz_convert(TZ).year == year].dropna()
    print("First valid mFRR timestamp:", own_year.index.min().tz_convert(TZ))
    print("Last valid mFRR timestamp:", own_year.index.max().tz_convert(TZ))
    records=[]
    for week in range(1, 53):
        start = pd.Timestamp(date.fromisocalendar(year, week, 1), tz=TZ)
        end = start + pd.DateOffset(weeks=1)
        hours = pd.date_range(start, end, freq="h", inclusive="left").tz_convert("UTC")
        observations = price.reindex(hours)
        count = int(observations.count()); coverage = count/len(hours)
        records.append(dict(year=year, week=week, week_start=start, week_end_exclusive=end,
            valid_hourly_observations=count, expected_hours=len(hours), coverage=coverage,
            weekly_mean_mfrr_price_eur_mw=observations.mean() if coverage>=.95 else np.nan,
            weekly_median_mfrr_price_eur_mw=observations.median() if coverage>=.95 else np.nan))
    weekly=pd.DataFrame(records).set_index("week").join(nve,validate="one_to_one")
    valid=weekly[["reservoir_filling_pct","reservoir_scarcity_pp","weekly_mean_mfrr_price_eur_mw"]].notna().all(axis=1)
    matched=weekly.loc[valid].copy()
    if year == 2024:
        prepare_2024_display(weekly, own_year)
        plot_original(weekly, year)
        return
    weekly.to_csv(OUT / "weekly_alignment_qa.csv")
    matched.to_csv(OUT / "no2_reservoir_mfrr_weekly_2025.csv")
    results=[]
    for target in ["weekly_mean_mfrr_price_eur_mw","weekly_median_mfrr_price_eur_mw"]:
        for driver in ["reservoir_filling_pct","reservoir_anomaly_pp","reservoir_scarcity_pp"]:
            _, stats=paired_statistics(matched[driver],matched[target])
            results.append(dict(driver=driver,target=target,**stats))
    correlations=pd.DataFrame(results)
    for target, group in correlations.groupby("target"):
        a=group.set_index("driver")
        for metric in ["pearson_r","spearman_rho"]:
            assert np.isclose(a.loc["reservoir_anomaly_pp",metric],-a.loc["reservoir_scarcity_pp",metric])
    correlations.to_csv(OUT / "correlations.csv",index=False)
    qa=dict(nve_weeks=len(nve),mfrr_weeks=len(weekly),mfrr_valid_weeks=int(weekly.coverage.ge(.95).sum()),
        matched_weeks=len(matched),unmatched_weeks=weekly.index[~valid].tolist(),
        failed_coverage_weeks=weekly.index[weekly.coverage.lt(.95)].tolist(),
        nve_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        reference="Computed from workbook NO2 observations 2005–2024, not pre-existing NVE summary columns",
        week_definition="ISO Monday–Sunday Europe/Oslo; NVE end-of-week snapshot paired retrospectively with same-week prices",
        week1_start=str(weekly.iloc[0].week_start),week52_end=str(weekly.iloc[-1].week_end_exclusive),
        zscore_interpretation="Positive scarcity z-score means above matched-2025 mean scarcity, not necessarily below historical median")
    json_write(OUT / "qa.json",qa)
    print(qa);print(correlations.to_string(index=False))
    plot_original(weekly, year)
    x=pd.DatetimeIndex(weekly.week_start)
    for target,suffix,word in [("weekly_mean_mfrr_price_eur_mw","standardized","mean"),
                              ("weekly_median_mfrr_price_eur_mw","standardized_median_diagnostic","median")]:
        values=matched[["reservoir_scarcity_pp",target]]
        z=(values-values.mean())/values.std(ddof=0).replace(0,np.nan)
        z=z.reindex(weekly.index)  # preserve excluded weeks as visible gaps
        z.to_csv(OUT / f"{suffix}_zscore.csv")
        fig,ax=plt.subplots(figsize=(13,5))
        ax.plot(x,z.reservoir_scarcity_pp,color=BLUE,marker=".",label="NO2 reservoir scarcity (standardized)")
        ax.plot(x,z[target],color="#82449b",marker="s",markersize=3,label=f"Weekly {word} mFRR CM Up price (standardized)")
        ax.axhline(0,color="gray",ls="--",lw=.8)
        ax.set_ylabel("Standardized weekly value (z-score)");ax.legend(frameon=False,fontsize=9)
        title="Hydrological state and mFRR CM Up capacity price in NO2, 2025"
        if word=="median":title+=" — median diagnostic"
        finish(fig,[ax],title,f"no2_reservoir_scarcity_mfrr_up_2025_{suffix}",
            "Sources: NVE and ENTSO-E. Positive scarcity z-score = greater scarcity than the matched-2025 average.\n"
            "Raw scarcity = historical median minus actual filling. Matched weeks only; ddof=0; no interpolation. Association, not causation.")


def prepare_2024_display(weekly, own_year):
    observed = weekly.weekly_mean_mfrr_price_eur_mw
    missing = observed.isna()
    sequences = []
    for _, group in missing.groupby(missing.ne(missing.shift()).cumsum()):
        if group.iloc[0]:
            sequences.append(group.index.tolist())
    print("Missing weekly sequences (before interpolation):", [(seq, len(seq)) for seq in sequences])
    plotted = observed.copy()
    flags = pd.Series(False, index=weekly.index)
    for seq in sequences:
        week = seq[0]
        if len(seq) == 1 and week-1 in observed.index and week+1 in observed.index:
            if pd.notna(observed.loc[week-1]) and pd.notna(observed.loc[week+1]):
                times = pd.DatetimeIndex(weekly.loc[[week-1, week, week+1], "week_start"])
                fraction = (times[1]-times[0])/(times[2]-times[0])
                plotted.loc[week] = observed.loc[week-1] + fraction*(observed.loc[week+1]-observed.loc[week-1])
                flags.loc[week] = True
    weekly["plotted_weekly_mean_mfrr_price_eur_mw"] = plotted
    weekly["mfrr_price_interpolated"] = flags
    assert plotted.loc[observed.notna()].equals(observed.dropna())
    assert not flags.loc[weekly.week_start < own_year.index.min()].any()
    weekly.to_csv(OUT / "no2_reservoir_mfrr_weekly_2024.csv")
    qa = dict(first_valid=str(own_year.index.min().tz_convert(TZ)),last_valid=str(own_year.index.max().tz_convert(TZ)),
        nve_weeks=int(weekly.reservoir_filling_pct.notna().sum()), observed_mfrr_weeks=int(observed.notna().sum()),
        matched_weeks=int((observed.notna() & weekly.reservoir_filling_pct.notna()).sum()),
        below_95_weeks=weekly.index[weekly.coverage.lt(.95)].tolist(),missing_sequences=sequences,
        interpolated_weeks=weekly.index[flags].tolist(),pre_market_interpolated=False,
        interpolation_usage="Visualization only; observed columns remain unchanged; no correlations use plotted values",
        historical_reference="2004–2023 reconstructed from NVE workbook")
    print(qa)
    json_write(OUT / "qa_2024.json",qa)


def plot_original(weekly, year, interpolate_display=False):
    x=pd.DatetimeIndex(weekly.week_start)
    fig, axes=plt.subplots(3,1,figsize=(13,9),sharex=True)
    axes[0].fill_between(x,weekly.historical_min_pct,weekly.historical_max_pct,color=BLUE,alpha=.12,label=f"Historical min–max ({year-20}–{year-1})")
    axes[0].plot(x,weekly.reservoir_filling_pct,color=BLUE,label="Actual reservoir filling")
    axes[0].plot(x,weekly.historical_median_pct,color=ORANGE,ls="--",label=f"Historical weekly median ({year-20}–{year-1})")
    axes[0].set_ylabel("Reservoir filling [%]");axes[0].legend(frameon=False,fontsize=8)
    axes[1].plot(x,weekly.reservoir_anomaly_pp,color=BLUE)
    axes[1].axhline(0,color="gray",ls="--",lw=.8)
    axes[1].set_ylabel("Reservoir anomaly [pp]")
    axes[1].set_title("Positive: above seasonal median; negative: below seasonal median",fontsize=10,loc="left")
    observed = weekly.weekly_mean_mfrr_price_eur_mw
    displayed = observed.copy()
    if interpolate_display:
        # Bridge isolated internal gaps only; never modify analytical values.
        isolated = observed.isna() & observed.shift().notna() & observed.shift(-1).notna()
        timed = pd.Series(observed.to_numpy(), index=x)
        filled = timed.interpolate(method="time", limit_area="inside")
        displayed.loc[isolated] = filled.to_numpy()[isolated.to_numpy()]
    axes[2].plot(x,displayed,color="#82449b")
    if year == 2024:
        for week in weekly.index[weekly.mfrr_price_interpolated]:
            segment = weekly.loc[week-1:week+1]
            axes[2].plot(pd.DatetimeIndex(segment.week_start), segment.plotted_weekly_mean_mfrr_price_eur_mw,
                         color="#82449b", ls="--", lw=1)
    axes[2].set_ylabel("Weekly mean mFRR CM Up\ncapacity price [EUR/MW/h]")
    finish(fig,axes,f"NO2 reservoir state and mFRR CM Up capacity price, {year}",
        f"no2_reservoir_state_mfrr_up_{year}_" + ("display_interpolated" if interpolate_display else "original"),
        ("Sources: NVE and ENTSO-E. NVE week-end snapshots; price means require ≥95% hourly coverage.\nIsolated missing price weeks are linearly interpolated for display only; analysis uses observed values." if interpolate_display else
         "Sources: NVE and ENTSO-E.\nmFRR CM observations begin during 2024; dashed segments interpolate isolated internal gaps for display only." if year == 2024 else
         "Sources: NVE and ENTSO-E. NVE week-end snapshots; price means require ≥95% hourly coverage. No interpolation."), year=year)


def finish(fig,axes,title,name,note,year=2025):
    for ax in axes:
        ax.grid(alpha=.2);ax.spines[["top","right"]].set_visible(False)
    axes[0].set_title(title,fontsize=13)
    axes[-1].set_xlim(pd.Timestamp(f"{year}-01-01",tz=TZ),pd.Timestamp(f"{year}-12-31",tz=TZ))
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(tz=TZ))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b",tz=TZ))
    axes[-1].set_xlabel("Month (week beginning)")
    fig.text(.5,.012,note,ha="center",fontsize=8)
    fig.tight_layout(rect=(0,.085,1,1))
    for ext in ["png","pdf"]:fig.savefig(OUT/f"{name}.{ext}",dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, choices=[2024, 2025], default=2025)
    run(parser.parse_args().year)
