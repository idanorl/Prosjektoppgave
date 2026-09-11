"""Retrospektiv ukesanalyse. Tilsig kopieres ikke ut til kunstige timedata."""
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

from .config import ROOT
from .process_local_sources_2025 import HOURS, process_nve, process_statnett

TARGET = "mfrr_up_price_eur_mw"
DRIVERS = {"da_price_EUR_MWh": "Døgnmarkedspris (EUR/MWh)",
           "useful_inflow_gwh": "Nyttbart tilsig (GWh per uke)",
           "wind_actual_MW": "Landbasert vind (MW)"}


def load_hourly(filename, column):
    """Les én UTC-timeserie; manglende fil gir NaN og synlig lav dekning."""
    path = ROOT / "Data/processed" / filename
    if not path.exists():
        path = path.with_name(path.stem + "_partial.csv")
    if not path.exists():
        return pd.Series(np.nan, index=HOURS, name=column)
    df = pd.read_csv(path, index_col=0)
    if df.shape[1] != 1 or column not in df:
        raise ValueError(f"Uventet skjema i {path.name}.")
    df.index = pd.to_datetime(df.index, utc=True)
    if df.index.duplicated().any() or not df.index.isin(HOURS).all():
        raise ValueError(f"Duplikater eller tider utenfor 2025 i {path.name}.")
    return pd.to_numeric(df[column], errors="raise").reindex(HOURS)


def weekly_table(hourly, hydro, min_coverage=.95):
    """Koble ukesmiddel av timedata til NVEs ukesenergi uten å fylle hull.

    Bare hele kalenderuker innenfor 2025 kan brukes. Dekningskravet gjelder
    hver timeserie separat; tilsiget beholdes i GWh per uke og snittes ikke.
    """
    local = hourly.tz_convert("Europe/Oslo")
    grouper = dict(rule="W-MON", label="left", closed="left")
    means = local.resample(**grouper).mean()
    counts = local.resample(**grouper).count()
    next_week = means.index + pd.DateOffset(weeks=1)
    # Kalenderuker rundt sommertid har 167 eller 169 timer, ellers 168.
    expected = pd.Series((next_week.tz_convert("UTC") - means.index.tz_convert("UTC")).total_seconds() / 3600, index=means.index)
    inside_year = local.resample(**grouper).size()
    complete_week = inside_year.eq(expected)
    means = means.where(counts.div(expected, axis=0) >= min_coverage).where(complete_week, axis=0)
    means["mfrr_up_price_median_eur_mw"] = local[TARGET].resample(**grouper).median().where(complete_week & (counts[TARGET]/expected >= min_coverage))
    means["mfrr_up_positive_volume_price_eur_mw"] = local[TARGET].where(local.mfrr_up_volume_mw > 0).resample(**grouper).mean().where(complete_week & (counts[TARGET]/expected >= min_coverage))
    quality = counts.div(expected, axis=0).add_suffix("_coverage")
    quality["expected_hours"] = expected
    quality["hours_inside_2025"] = inside_year
    quality["complete_calendar_week"] = complete_week
    means.index = means.index.tz_convert("UTC")
    quality.index = quality.index.tz_convert("UTC")
    h = hydro.copy()
    h.index = pd.DatetimeIndex(pd.to_datetime(h.week_start_utc, utc=True))
    h = h[["useful_inflow_gwh", "hydrological_balance_gwh", "reservoir_deviation_gwh"]]
    result = means.join(h, validate="one_to_one")
    # NVE inneholder hele ISO-uker. Ikke sammenlign en hel ukes tilsig med delukepriser.
    result.loc[~complete_week.to_numpy(), h.columns] = np.nan
    result.index.name = quality.index.name = "week_start_utc"
    return result, quality


def coefficients(x, y):
    """Returner antall gyldige par, Pearson og rangkorrelasjonen Spearman."""
    paired = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
    if len(paired) < 3 or paired.x.nunique() < 2 or paired.y.nunique() < 2:
        return len(paired), float("nan"), float("nan")
    return len(paired), paired.x.corr(paired.y), paired.x.rank().corr(paired.y.rank())


def correlation_table(weekly):
    """Beregn nivåkorrelasjon og fire følsomhetsanalyser per forklaringsvariabel."""
    rows = []
    for driver in DRIVERS:
        x, y = weekly[driver], weekly[TARGET]
        # Differanser og lag beregnes FØR manglende par fjernes. Ellers kan
        # en forskjell over flere uker feilaktig bli tolket som én ukeendring.
        variants = {"level": (x, y), "consecutive_week_change": (x.diff(), y.diff()),
                    "driver_previous_week": (x.shift(1), y),
                    "reserve_weekly_median": (x, weekly.mfrr_up_price_median_eur_mw),
                    "positive_procured_volume": (x, weekly.mfrr_up_positive_volume_price_eur_mw)}
        for transformation, (a, b) in variants.items():
            n, pearson, spearman = coefficients(a, b)
            rows.append(dict(driver=driver, transformation=transformation, n_weeks=n,
                             pearson=pearson, spearman=spearman))
    return pd.DataFrame(rows)


def make_plots(weekly, correlations, output):
    """Lagre ukesoversikt og spredningsplott som PNG/PDF; hvert punkt er en uke."""
    x = weekly.index.tz_convert("Europe/Oslo")
    fig, axes = plt.subplots(4, 1, figsize=(13, 10), sharex=True)
    for ax, (col, label), color in zip(axes, [(TARGET, "mFRR CM opp (EUR/MW, timeperiode)"), *DRIVERS.items()], ["#82449b", "#d67622", "#176b87", "#26956b"]):
        ax.plot(x, weekly[col], color=color, marker=".", lw=1.4)
        ax.set_ylabel(label, fontsize=9)
        ax.grid(alpha=.2)
    axes[0].set_title("NO2 2025: ukesmiddelpriser og vind, ukesenergi for tilsig")
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(tz="Europe/Oslo"))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m.%Y", tz="Europe/Oslo"))
    fig.text(.5, .015, "Kilder: Statnett, ENTSO-E og NVE. Hele kalenderuker, minst 95 % timedekning. Hull beholdes.", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, .035, 1, 1))
    fig.savefig(output / "2025_weekly_overview.png", dpi=160)
    fig.savefig(output / "2025_weekly_overview.pdf")
    plt.close(fig)
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), sharey=True)
    panels = [
        ("da_price_EUR_MWh", "A) Weekly mean day-ahead price", "Day-ahead price (EUR/MWh)"),
        ("useful_inflow_gwh", "B) Weekly useful inflow", "Useful inflow (GWh/week)"),
        ("wind_actual_MW", "C) Weekly mean onshore wind", "Onshore wind (MW)"),
    ]
    for ax, (driver, title, xlabel) in zip(axes, panels):
        # Ukedataene er allerede kvalitetsfiltrert. Fjern bare manglende par;
        # ingen interpolering eller gjentakelse av tilsig på timeaksen.
        paired = weekly[[driver, TARGET]].dropna()
        stats = correlations.loc[
            (correlations.driver == driver) & (correlations.transformation == "level")
        ].iloc[0]
        ax.scatter(paired[driver], paired[TARGET], s=38, color="#176b87", alpha=.85, zorder=3)
        if len(paired) >= 2 and paired[driver].nunique() >= 2:
            # Enkel rett linje som visuell retningshjelp, ikke en kausal modell.
            slope, intercept = np.polyfit(paired[driver], paired[TARGET], 1)
            line_x = np.array([paired[driver].min(), paired[driver].max()])
            ax.plot(line_x, slope * line_x + intercept, color="#b87545", lw=2, zorder=2)
        ax.set_xlabel(xlabel, fontsize=11)
        ax.set_ylabel("mFRR CM Up price (EUR/MW)", fontsize=11)
        ax.set_title(
            f"{title}\n"
            f"n = {int(stats.n_weeks)} | Pearson r = {stats.pearson:.2f} | Spearman ρ = {stats.spearman:.2f}",
            fontsize=10, pad=12,
        )
        ax.grid(alpha=.15)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="y", labelleft=True)
    fig.suptitle("Weekly relationships with mFRR capacity prices in NO2, 2025", fontsize=16)
    fig.text(
        .5, .025,
        "Each point represents one week. Correlations describe association, not causation.",
        ha="center", fontsize=11,
    )
    fig.tight_layout(rect=(0, .07, 1, .92))
    fig.savefig(output / "2025_correlations.png", dpi=160)
    fig.savefig(output / "2025_correlations.pdf")
    plt.close(fig)


def main():
    """Behandle lokale råfiler, sammenstill data og skriv analyseresultater.

    Henter ikke data fra nettverket. Oppdaterer Data/processed for Statnett
    og NVE samt tabeller og figurer under outputs/review_2025.
    """
    hourly = process_statnett()
    hydro = process_nve()
    for filename, column in [("day_ahead_no2_2025_hourly.csv", "da_price_EUR_MWh"),
                             ("wind_actual_no2_2025_hourly.csv", "wind_actual_MW"),
                             ("wind_forecast_no2_2025_hourly.csv", "wind_forecast_MW")]:
        hourly[column] = load_hourly(filename, column)
    hourly["wind_error_MW"] = hourly.wind_actual_MW - hourly.wind_forecast_MW
    weekly, quality = weekly_table(hourly, hydro)
    correlations = correlation_table(weekly)
    output = ROOT / "outputs/review_2025"
    output.mkdir(parents=True, exist_ok=True)
    hourly.to_csv(output / "combined_hourly_2025.csv")
    weekly.to_csv(output / "combined_weekly_2025.csv")
    quality.to_csv(output / "weekly_coverage.csv")
    correlations.to_csv(output / "correlations.csv", index=False)
    hourly.nlargest(10, TARGET)[[TARGET, "mfrr_up_volume_mw"]].to_csv(output / "largest_reserve_prices.csv")
    make_plots(weekly, correlations, output)
    summary = {"hourly_coverage": hourly.notna().sum().to_dict(),
               "n_complete_cases_weeks": int(weekly[[TARGET, *DRIVERS]].dropna().shape[0]),
               "sources": ["Statnett mFRR CM Up, NO2", "ENTSO-E A44; A75/A69 B19", "NVE hydrologiske data, Export"],
               "interpretation": "Retrospective association. Weekly inflow availability unknown. One year cannot establish causality.",
               "coverage_policy": "Whole calendar weeks and >=95% valid hourly observations per series; no imputation."}
    (output / "analysis_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(correlations.to_string(index=False))
    print(f"Figurer og tabeller: {output}")


if __name__ == "__main__":
    main()
