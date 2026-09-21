"""Fem enkle møtefigurer fra én timetabell; ingen prediksjonsmodell.

Alle korrelasjoner bruker parvise, komplette timer innen samme kalenderår.
Månedsbeløp er summer av timevise pris × volum, ikke produkt av middelverdier.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import pandas as pd

from .hourly_data import OUTPUT, PRODUCTS, TZ

BLUE, ORANGE = "#286887", "#b56838"


def paired_statistics(x, y):
    pair = pd.concat([x.rename("x"), y.rename("y")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    varies = len(pair) >= 3 and pair.x.nunique() > 1 and pair.y.nunique() > 1
    return pair, dict(n=len(pair), pearson_r=pair.x.corr(pair.y) if varies else np.nan,
                      spearman_rho=pair.x.rank().corr(pair.y.rank()) if varies else np.nan)


def monthly_values(table, share, minimum_coverage):
    """En rad per lokal kalendermåned/produkt. Ingen oppskalering av mangler.

    Prisene gjelder ett MW i én leveransetime. Derfor er P_t * V_t EUR for
    timen. Dette er et brutto innkjøpsanslag før avkortninger og særavtaler.
    """
    if not 0 <= share <= 1:
        raise ValueError("Produsentandel må være mellom 0 og 1.")
    if table.index.has_duplicates or not (table.index.to_series().diff().dropna() == pd.Timedelta(hours=1)).all():
        raise ValueError("Markedsverdi krever et komplett timegitter uten duplikater.")
    rows = []
    calendar = table.index.tz_convert(TZ)
    for (year, month), part in table.groupby([calendar.year, calendar.month]):
        begin = pd.Timestamp(year=int(year), month=int(month), day=1, tz=TZ)
        expected = int(((begin + pd.DateOffset(months=1)).tz_convert("UTC")-begin.tz_convert("UTC"))/pd.Timedelta(hours=1))
        for product in PRODUCTS:
            price, volume = part[f"{product}_price_eur_mw"], part[f"{product}_volume_mw"]
            valid = price.notna() & volume.notna()
            observed = (price*volume).sum(min_count=1)
            coverage = valid.sum()/expected
            rows.append(dict(product=product, year=year, month=month, expected_hours=expected,
                             paired_hours=int(valid.sum()), coverage=coverage,
                             meets_coverage=coverage >= minimum_coverage,
                             observed_value_eur=observed, illustrative_share=share,
                             illustrative_value_eur=share*observed,
                             mean_price_eur_mw=price.mean(), mean_volume_mw=volume.mean()))
    return pd.DataFrame(rows)


def save(fig, name, title, note):
    fig.suptitle(title, fontsize=15, fontweight="bold", y=0.985)
    fig.text(0.5, 0.012, note, ha="center", va="bottom", fontsize=9)
    fig.tight_layout(rect=(0, 0.055, 1, 0.957), h_pad=2.2, w_pad=2.2)
    for ext in ["png", "pdf"]:
        fig.savefig(OUTPUT / "figures" / f"{name}.{ext}", dpi=170, facecolor="white")
    plt.close(fig)


def scatter(ax, x, y, xlabel, label):
    pair, stats = paired_statistics(x, y)
    ax.scatter(pair.x, pair.y, s=6, alpha=0.14, color=BLUE, edgecolors="none", rasterized=True)
    if len(pair) >= 3 and pair.x.nunique() > 1 and pair.y.nunique() > 1:
        slope, intercept = np.polyfit(pair.x.to_numpy(), pair.y.to_numpy(), 1)
        span = np.array([pair.x.min(), pair.x.max()])
        ax.plot(span, slope*span+intercept, color=ORANGE, lw=1.6)
    ax.set(title=label, xlabel=xlabel, ylabel="Capacity price (EUR/MW)")
    ax.text(0.03, 0.96, f"n = {stats['n']:,} | r = {stats['pearson_r']:.2f} | ρ = {stats['spearman_rho']:.2f}",
            transform=ax.transAxes, va="top", fontsize=9,
            bbox=dict(facecolor="white", edgecolor="none", alpha=0.85))


def analysis_tables(table, cfg):
    monthly = monthly_values(table, cfg["producer_share"], cfg["monthly_min_coverage"])
    monthly.to_csv(OUTPUT / "tables" / "monthly_procurement_value.csv", index=False)
    correlations, annual, errors, shares = [], [], [], []
    for year, part in table.groupby(table.index.tz_convert(TZ).year):
        for area in ["no2", "no"]:
            error = part[f"load_error_{area}_mw"].dropna()
            errors.append(dict(year=year, area=area, n=len(error), bias_mw=error.mean(), mae_mw=error.abs().mean()))
        for product in PRODUCTS:
            price = part[f"{product}_price_eur_mw"]
            volume = part[f"{product}_volume_mw"]
            valid = price.notna() & volume.notna()
            value = (price*volume).sum(min_count=1)
            annual.append(dict(year=year, product=product, price_hours=int(price.count()), volume_hours=int(volume.count()),
                               paired_hours=int(valid.sum()), expected_hours=len(part), coverage=valid.mean(),
                               mean_price_eur_mw=price.mean(), median_price_eur_mw=price.median(),
                               p90_price_eur_mw=price.quantile(.9), max_price_eur_mw=price.max(),
                               mean_volume_mw=volume.mean(), observed_value_eur=value,
                               illustrative_value_eur=cfg["producer_share"]*value))
            explanatory = [c for c in part if c.startswith(("load_actual_", "load_forecast_", "load_error_", "load_abs_error_", "da_price_"))]
            for x in explanatory:
                for y in [f"{product}_price_eur_mw", f"{product}_volume_mw"]:
                    _, stats = paired_statistics(part[x], part[y])
                    correlations.append(dict(year=year, x=x, y=y, **stats))
    calendar = table.index.tz_convert(TZ)
    for (year, month), part in table.groupby([calendar.year, calendar.month]):
        pair = part[["load_actual_no2_mw", "load_actual_no_mw"]].dropna()
        total = pair.load_actual_no_mw.sum(min_count=1)
        shares.append(dict(year=year, month=month, paired_hours=len(pair), expected_hours=len(part),
                           no2_share_of_national_load=pair.load_actual_no2_mw.sum(min_count=1)/total if total > 0 else np.nan))
    for name, rows in [("correlations_hourly", correlations), ("annual_comparison", annual),
                       ("load_forecast_errors", errors), ("no2_share_of_national_load", shares)]:
        pd.DataFrame(rows).to_csv(OUTPUT / "tables" / f"{name}.csv", index=False)
    return monthly


def make_figures(table, cfg):
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .18,
                         "axes.spines.top": False, "axes.spines.right": False})
    monthly = analysis_tables(table, cfg)
    current = table.loc[table.index.tz_convert(TZ).year == 2025]
    local_time = current.index.tz_convert(TZ)

    # 1: nasjonal last er veileders hovedspørsmål. Egne akser beholder enhetene.
    fig, axes = plt.subplots(3, 2, figsize=(15, 11), sharex=True)
    for ax, (product, label) in zip(axes.flat, PRODUCTS.items()):
        ax.plot(local_time, current[f"{product}_price_eur_mw"], color=BLUE, lw=.55, alpha=.8)
        ax.set(title=label, ylabel="Capacity price (EUR/MW)")
        load_axis = ax.twinx()
        load_axis.plot(local_time, current.load_actual_no_mw/1000, color=ORANGE, lw=.5, alpha=.38)
        load_axis.set_ylabel("Norway actual load (GW)", color=ORANGE)
        load_axis.grid(False)
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2, tz=TZ))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=TZ))
    save(fig, "01_reserve_price_and_load_2025", "Hourly reserve capacity prices and Norway load — NO2, 2025",
         "Blue: capacity price (left axis). Orange: national load (right axis). Different units and axis scales.\nMissing hours are not filled. No activation energy or wind is included.")

    # 2: de to geografiene sammenlignes hver for seg, på de samme UTC-timene.
    fig, axes = plt.subplots(6, 2, figsize=(13, 21))
    for row, (product, label) in enumerate(PRODUCTS.items()):
        for col, (area, region) in enumerate([("no", "Norway"), ("no2", "NO2")]):
            scatter(axes[row, col], current[f"load_actual_{area}_mw"], current[f"{product}_price_eur_mw"],
                    f"{region} actual load (MW)", label)
    save(fig, "02_load_price_scatter_2025", "Hourly load and reserve capacity prices — NO2, 2025",
         "Each point is one paired delivery hour. r: Pearson; ρ: Spearman. Trend lines are visual aids.\nRetrospective association, not causation. No missing values are interpolated.")

    # 3: timene beholdes; år legges på samme måned/dag-akse kun for visning.
    fig, axes = plt.subplots(6, 2, figsize=(15, 18), sharex=True)
    for row, (product, label) in enumerate(PRODUCTS.items()):
        for year, color in [(2024, BLUE), (2025, ORANGE)]:
            part = table.loc[table.index.tz_convert(TZ).year == year]
            dates = part.index.tz_convert(TZ)
            display_dates = pd.to_datetime([d.replace(year=2024, tzinfo=None) for d in dates])
            for col, field in enumerate(["price_eur_mw", "volume_mw"]):
                axes[row, col].plot(display_dates, part[f"{product}_{field}"], color=color, lw=.45, alpha=.65, label=str(year))
        for col, unit in enumerate(["Capacity price (EUR/MW)", "Procured capacity (MW)"]):
            axes[row, col].set(title=label, ylabel=unit)
            axes[row, col].xaxis.set_major_locator(mdates.MonthLocator(interval=2))
            axes[row, col].xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        axes[row, 0].legend(loc="upper right", fontsize=8)
    save(fig, "03_capacity_2024_vs_2025", "Hourly capacity prices and procured volumes — NO2, 2024 vs 2025",
         "Year overlay by local month/day, for display only. Missing periods remain gaps.\nDaily mFRR CM starts in February 2024; dynamic procurement starts at clearing on 12 February 2025.")

    # 4: sum(P_t V_t), aldri mean(P) * mean(V). Skravering viser ufullstendig måned.
    fig, axes = plt.subplots(3, 2, figsize=(15, 11))
    for ax, (product, label) in zip(axes.flat, PRODUCTS.items()):
        for year, color, offset in [(2024, BLUE, -.2), (2025, ORANGE, .2)]:
            part = monthly.loc[(monthly["product"] == product) & (monthly.year == year)].set_index("month").reindex(range(1, 13))
            bars = ax.bar(np.arange(1, 13)+offset, part.observed_value_eur/1e6, width=.38, color=color, alpha=.8)
            for bar, (_, record) in zip(bars, part.iterrows()):
                if record.coverage < cfg["monthly_min_coverage"]:
                    bar.set_hatch("///")
                    bar.set_edgecolor("#333333")
                if record.paired_hours == 0:
                    ax.text(bar.get_x()+bar.get_width()/2, 0, "×", ha="center", va="bottom", color=color)
            ax.plot(np.arange(1, 13)+offset, part.illustrative_value_eur/1e6, color=color, ls=":", lw=1.4)
        ax.set(title=label, xlabel="Month", ylabel="Observed procurement value (million EUR)", xticks=range(1, 13))
    fig.legend(handles=[Patch(color=BLUE, label="2024"), Patch(color=ORANGE, label="2025"),
                        Patch(facecolor="white", hatch="///", label=f"Coverage < {cfg['monthly_min_coverage']:.0%}")],
               loc="upper center", bbox_to_anchor=(.5, .952), ncol=3, frameon=False)
    save(fig, "04_monthly_procurement_value", "Estimated monthly capacity procurement value — NO2, 2024 vs 2025",
         f"Observed sum of hourly price × procured MW; no extrapolation. ×: no paired data, not zero value.\nDotted lines: illustrative {cfg['producer_share']:.0%} share of cleared capacity, not Lyse revenue or profit.")

    # 5: faktisk minus prognose er en realisert, retrospektiv feil.
    fig, axes = plt.subplots(2, 2, figsize=(15, 9), sharex=True)
    for col, (area, region) in enumerate([("no2", "NO2"), ("no", "Norway")]):
        actual, forecast = current[f"load_actual_{area}_mw"], current[f"load_forecast_{area}_mw"]
        axes[0, col].plot(local_time, actual, color=BLUE, lw=.5, label="Actual")
        axes[0, col].plot(local_time, forecast, color=ORANGE, lw=.5, alpha=.7, label="Day-ahead forecast")
        axes[0, col].set(title=region, ylabel="Load (MW)")
        axes[0, col].legend(fontsize=9)
        error = current[f"load_error_{area}_mw"]
        axes[1, col].plot(local_time, error, color=BLUE, lw=.5)
        axes[1, col].axhline(0, color="#666666", lw=.7)
        axes[1, col].set(title=f"MAE = {error.abs().mean():,.0f} MW | Bias = {error.mean():,.0f} MW | n = {error.count():,}",
                         ylabel="Actual − day-ahead forecast (MW)")
        axes[1, col].xaxis.set_major_locator(mdates.MonthLocator(interval=2, tz=TZ))
        axes[1, col].xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=TZ))
    save(fig, "05_load_forecast_and_error_2025", "Actual load, day-ahead forecast and realized error — 2025",
         "Retrospective: realized errors were not known when capacity was procured.\nHistorical ENTSO-E forecast snapshot; the initially published auction-time vintage is not certified.")
