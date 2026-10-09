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
    for text in list(fig.texts):
        if text.get_gid() == "figure_note":
            text.remove()
    fig.text(0.5, 0.012, note, ha="center", va="bottom", fontsize=9, gid="figure_note")
    fig.tight_layout(rect=(0, 0.055, 1, 0.957), h_pad=2.2, w_pad=2.2)
    for ext in ["png", "pdf"]:
        destination = OUTPUT / "figures" / f"{name}.{ext}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(destination, dpi=170, facecolor="white")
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


def make_figures(table, cfg, refresh_tables=True):
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .18,
                         "axes.spines.top": False, "axes.spines.right": False})
    # Ved ren figurredigering trenger eksisterende analysetabeller ikke skrives.
    monthly = analysis_tables(table, cfg) if refresh_tables else monthly_values(table, cfg["producer_share"], cfg["monthly_min_coverage"])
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
    save(fig, "supplementary/previous_overviews/01_reserve_price_and_load_2025", "Hourly reserve capacity prices and Norway load — NO2, 2025",
         "Blue: capacity price (left axis). Orange: national load (right axis). Different units and axis scales.\nMissing hours are not filled. No activation energy or wind is included.")

    # 2: de to geografiene sammenlignes hver for seg, på de samme UTC-timene.
    fig, axes = plt.subplots(6, 2, figsize=(13, 21))
    for row, (product, label) in enumerate(PRODUCTS.items()):
        for col, (area, region) in enumerate([("no", "Norway"), ("no2", "NO2")]):
            scatter(axes[row, col], current[f"load_actual_{area}_mw"], current[f"{product}_price_eur_mw"],
                    f"{region} actual load (MW)", label)
    save(fig, "supplementary/previous_overviews/02_load_price_scatter_2025", "Hourly load and reserve capacity prices — NO2, 2025",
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
    save(fig, "supplementary/previous_overviews/03_capacity_2024_vs_2025", "Hourly capacity prices and procured volumes — NO2, 2024 vs 2025",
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
        ax.set(title=label, xlabel="Month", ylabel="Estimated procurement value (million EUR)", xticks=range(1, 13))
    fig.legend(handles=[Patch(color=BLUE, label="2024"), Patch(color=ORANGE, label="2025"),
                        Patch(facecolor="white", hatch="///", label=f"Coverage < {cfg['monthly_min_coverage']:.0%}")],
               loc="upper center", bbox_to_anchor=(.5, .952), ncol=3, frameon=False)
    save(fig, "04_monthly_procurement_value_no_share", "Estimated monthly capacity procurement value — NO2, 2024 vs 2025",
         "")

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
    save(fig, "supplementary/previous_overviews/05_load_forecast_and_error_2025", "Actual load, day-ahead forecast and realized error — 2025",
         "Retrospective: realized errors were not known when capacity was procured.\nHistorical ENTSO-E forecast snapshot; the initially published auction-time vintage is not certified.")
    meeting_figures(table, monthly, cfg)


def daily_display(series):
    """Dagsmiddel kun for visning; krev alle 23/24/25 timer i lokalt døgn."""
    local = series.tz_convert(TZ)
    result = local.resample("D").mean()
    expected = pd.Series([
        ((day + pd.DateOffset(days=1)).tz_convert("UTC")-day.tz_convert("UTC"))/pd.Timedelta(hours=1)
        for day in result.index], index=result.index)
    return result.where(local.resample("D").count().eq(expected))


def meeting_scatter(x, y, xlabel, title, name):
    pair, stats = paired_statistics(x, y)
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.scatter(pair.x, pair.y, s=9, alpha=.22, color=BLUE, edgecolors="none", rasterized=True)
    ax.set(xlabel=xlabel, ylabel="Capacity price (EUR/MW)")
    ax.text(.02, .97, f"Pearson r = {stats['pearson_r']:.2f}   Spearman ρ = {stats['spearman_rho']:.2f}   n = {stats['n']:,}",
            transform=ax.transAxes, va="top", fontsize=9)
    save(fig, name, title, "Hourly paired observations. All extremes retained. Association, not causation.")
    if len(pair) and pair.y.max() > 250:
        # Egen, tydelig merket detaljvisning. Hovedfiguren viser hele prisområdet.
        ax.set_ylim(-5, 250)
        outside = int(((pair.y < -5) | (pair.y > 250)).sum())
        save(fig, "supplementary/detail_views/" + name.split("/")[-1] + "_detail", title,
             f"Detail view: −5 to 250 EUR/MW; {outside} observations outside view, retained in full-range figure.\nStatistics use ALL paired hours. No observations removed from calculations.")


def meeting_figures(table, monthly, cfg):
    """Møtefigurer fra eksisterende timedata; øvrige produkter i supplementary."""
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .18,
                         "axes.spines.top": False, "axes.spines.right": False})
    current = table.loc[table.index.tz_convert(TZ).year == 2025]
    coverage = []
    for year, part in table.groupby(table.index.tz_convert(TZ).year):
        for product, label in PRODUCTS.items():
            price, volume = part[f"{product}_price_eur_mw"], part[f"{product}_volume_mw"]
            valid = price.notna() & volume.notna()
            coverage.append(dict(product=label, year=year, expected_hours=len(part),
                                 price_hours=int(price.count()), volume_hours=int(volume.count()),
                                 paired_hours=int(valid.sum()), coverage_percent=100*valid.mean()))
    quality = pd.DataFrame(coverage)
    quality.to_csv(OUTPUT / "tables" / "meeting_coverage_by_product_year.csv", index=False)
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.axis("off")
    cells = []
    for label in PRODUCTS.values():
        parts = quality.loc[quality['product'].eq(label)].set_index("year")
        cells.append([label]+[f"{parts.loc[y, 'paired_hours']:,} / {parts.loc[y, 'expected_hours']:,} ({parts.loc[y, 'coverage_percent']:.2f}%)" for y in [2024, 2025]])
    grid = ax.table(cellText=cells, colLabels=["Product", "2024", "2025"], cellLoc="left", loc="center")
    grid.auto_set_font_size(False)
    grid.set_fontsize(10)
    grid.scale(1, 2)
    save(fig, "meeting/00_data_coverage", "Capacity data coverage in NO2, 2024–2025",
         "Paired price/volume hours. Daily mFRR CM starts in February 2024.\nMissing observations remain missing; years are not equally covered.")

    for product, label in PRODUCTS.items():
        folder = "meeting" if product == "mfrr_up" else "supplementary"
        price, volume = current[f"{product}_price_eur_mw"], current[f"{product}_volume_mw"]
        fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
        for ax, series, ylabel in zip(axes, [price, volume], ["Capacity price (EUR/MW)", "Procured capacity (MW)"]):
            daily = daily_display(series)
            ax.plot(daily.index, daily, color=BLUE, lw=1.2)
            ax.set_ylabel(ylabel)
        axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=2, tz=TZ))
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=TZ))
        save(fig, f"{folder}/01_{product}_daily_price_volume_2025", f"{label} capacity price and procured volume in NO2, 2025",
             "Daily means for display; only complete local days. Calculations remain hourly.\nExtreme hours are included in daily means; no interpolation.")
        meeting_scatter(current.load_actual_no_mw, price, "Norway actual total load (MW)",
                        f"Norway load and {label} capacity price, 2025", f"{folder}/02_norway_load_vs_{product}_price_2025")
        meeting_scatter(volume, price, "Procured capacity (MW)",
                        f"Procured {label} capacity and capacity price in NO2, 2025", f"{folder}/03_{product}_volume_vs_price_2025")
        for number, field, ylabel, title in [
            (4, "mean_price_eur_mw", "Monthly average capacity price (EUR/MW)", f"Monthly {label} capacity price in NO2, 2024–2025"),
            (5, "mean_volume_mw", "Average procured capacity (MW)", f"Monthly procured {label} capacity in NO2, 2024–2025"),
            (6, "observed_value_eur", "Estimated procurement value (million EUR)", f"Estimated monthly {label} procurement value in NO2")]:
            fig, ax = plt.subplots(figsize=(10, 6))
            for year, color, offset in [(2024, BLUE, -.2), (2025, ORANGE, .2)]:
                part = monthly.loc[monthly['product'].eq(product) & monthly.year.eq(year)].set_index("month").reindex(range(1, 13))
                values = part[field]/(1e6 if number == 6 else 1)
                bars = ax.bar(np.arange(1, 13)+offset, values, width=.38, color=color, label=str(year), alpha=.85)
                for bar, (_, record) in zip(bars, part.iterrows()):
                    if record.coverage < cfg["monthly_min_coverage"]:
                        bar.set_hatch("///")
                        bar.set_edgecolor("#555555")
                    if pd.isna(record[field]):
                        ax.text(bar.get_x()+bar.get_width()/2, .015, "×", transform=ax.get_xaxis_transform(), color=color, ha="center")
            ax.set(xlabel="Month", ylabel=ylabel, xticks=range(1, 13))
            ax.legend(handles=[Patch(color=BLUE, label="2024"), Patch(color=ORANGE, label="2025")], frameon=False)
            filename = {4: "monthly_price_2024_2025", 5: "monthly_volume_2024_2025", 6: "monthly_procurement_value_2024_2025"}[number]
            note = f"Hourly observations; no extrapolation. Hatching: paired coverage below {cfg['monthly_min_coverage']:.0%}; ×: no data."
            note += "\nSee coverage table: 2024 mFRR starts in February; years have different market conditions."
            save(fig, f"{folder}/{number:02d}_{product}_{filename}", title, note)

    largest = current.loc[current.load_error_no_mw.abs().nlargest(10).index,
                          ["time_local", "load_actual_no_mw", "load_forecast_no_mw", "load_error_no_mw"]]
    largest.to_csv(OUTPUT / "tables" / "norway_load_forecast_error_top10_2025.csv", index_label="time_utc")
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.plot(current.index.tz_convert(TZ), current.load_error_no_mw, color=BLUE, lw=.65)
    ax.axhline(0, color="#777777", lw=.7)
    ax.set_ylabel("Forecast error: actual − forecast (MW)")
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2, tz=TZ))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=TZ))
    save(fig, "meeting/07_norway_load_forecast_error_2025", "Day-ahead load forecast error in Norway, 2025",
         "Hourly reported errors, including extremes. 30 March anomalies remain unresolved; see review.\nRetrospective observations; original auction-time forecast vintage is not certified.")
    # Figur 8 er bevisst ikke laget: kildeavvikene 30. mars er ikke avklart.
    mfrr_year_comparison(monthly, cfg)
    mfrr_up_load_distribution(table)
    mfrr_up_load_year_comparison(table)


def load_quintile_statistics(load, price):
    """Fem lastgrupper fra samme gyldige timepar som scatteren; behold ekstremene."""
    pair, _ = paired_statistics(load, price)
    # Like lastverdier holdes samlet. qcut feiler hvis fem ulike grenser ikke finnes.
    groups, edges = pd.qcut(pair.x, 5, labels=False, retbins=True)
    rows = []
    for group in range(5):
        part = pair.loc[groups.eq(group)]
        quantiles = part.y.quantile([.5, .75, .9, .95], interpolation="linear")
        rows.append({
            "quintile": group + 1,
            "load_lower_bound_mw": edges[group],
            "load_upper_bound_mw": edges[group + 1],
            "lower_inclusive": group == 0,
            "upper_inclusive": True,
            "observed_load_min_mw": part.x.min(),
            "observed_load_max_mw": part.x.max(),
            "n": len(part),
            "median_price_eur_mw": quantiles.loc[.5],
            "p75_price_eur_mw": quantiles.loc[.75],
            "p90_price_eur_mw": quantiles.loc[.9],
            "p95_price_eur_mw": quantiles.loc[.95],
            "mean_price_eur_mw": part.y.mean(),
        })
    return pd.DataFrame(rows)


def mfrr_up_load_distribution(table):
    """Ny komplementær figur og tabell; skriver ikke eksisterende figurer eller data."""
    current = table.loc[table.index.tz_convert(TZ).year == 2025]
    stats = load_quintile_statistics(current.load_actual_no_mw, current.mfrr_up_price_eur_mw)
    folder = OUTPUT / "tables"
    folder.mkdir(parents=True, exist_ok=True)
    stats.to_csv(folder / "mfrr_up_price_by_load_quintile_2025.csv", index=False)

    fig, ax = plt.subplots(figsize=(12, 7))
    for field, label, color, marker in [
        ("median", "Median", BLUE, "o"),
        ("p75", "75th percentile", "#579478", "s"),
        ("p90", "90th percentile", ORANGE, "^"),
        ("p95", "95th percentile", "#806697", "D"),
    ]:
        ax.plot(stats.quintile, stats[f"{field}_price_eur_mw"],
                label=label, color=color, marker=marker, lw=1.7, markersize=6)
    labels = [f"Q{r.quintile}: {r.load_lower_bound_mw:,.1f}–{r.load_upper_bound_mw:,.1f}\n(n = {r.n:,})"
              for r in stats.itertuples(index=False)]
    ax.set_xticks(stats.quintile, labels, fontsize=9)
    ax.set(xlabel="Norway actual total load (MW; quintile boundaries rounded to 0.1 MW)",
           ylabel="mFRR CM Up capacity price (EUR/MW)", xlim=(.7, 5.3))
    ax.grid(axis="y", alpha=.18)
    ax.grid(axis="x", visible=False)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, ncol=2, loc="upper left")
    save(fig, "meeting/10_mfrr_up_price_distribution_by_load_2025",
         "mFRR CM upward capacity price distribution by Norwegian load level, 2025",
         "Load groups contain approximately equal numbers of hourly observations.\n"
         "Price quantiles are calculated from all observations within each group.")
    return stats


def load_quintile_year_statistics(table, common_window=False):
    """Beregn egne kvintiler per år og utvalg, med kalendergrenser i norsk tid."""
    results = []
    for year in [2024, 2025]:
        start = pd.Timestamp(f"{year}-02-12" if common_window else f"{year}-01-01", tz=TZ)
        end = pd.Timestamp(f"{year + 1}-01-01", tz=TZ)
        current = table.loc[(table.index >= start) & (table.index < end)]
        pair, _ = paired_statistics(current.load_actual_no_mw, current.mfrr_up_price_eur_mw)
        stats = load_quintile_statistics(pair.x, pair.y)
        stats.insert(0, "year", year)
        stats.insert(0, "window", "common_window" if common_window else "all_available")
        stats["window_start_local"] = start.isoformat()
        stats["window_end_exclusive_local"] = end.isoformat()
        stats["first_paired_hour_local"] = pair.index.min().tz_convert(TZ).isoformat()
        stats["last_paired_hour_local"] = pair.index.max().tz_convert(TZ).isoformat()
        results.append(stats)
    return pd.concat(results, ignore_index=True)


def mfrr_up_load_year_comparison(table):
    """To nye årsfigurer og CSV-er; eksisterende 2025-figur skrives ikke her."""
    tables = OUTPUT / "tables"
    figures = OUTPUT / "figures" / "meeting"
    tables.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    results = {name: load_quintile_year_statistics(table, common)
               for name, common in [("all_available", False), ("common_window", True)]}
    fields = [("median", "Median", BLUE, "o"),
              ("p75", "75th percentile", "#579478", "s"),
              ("p90", "90th percentile", ORANGE, "^"),
              ("p95", "95th percentile", "#806697", "D")]
    # Samme skala også mellom de to utvalgsfigurene. Ingen prisobservasjoner klippes.
    values = pd.concat(results.values())[[f"{field}_price_eur_mw" for field, *_ in fields]]
    lower, upper = min(0., values.min().min()), values.max().max()
    padding = max((upper - lower) * .08, 1.)
    for window, stats in results.items():
        stem = f"mfrr_up_load_quintiles_2024_2025_{window}"
        stats.to_csv(tables / f"{stem}.csv", index=False)
        fig, axes = plt.subplots(1, 2, figsize=(15, 7), sharey=True)
        for ax, year, letter in zip(axes, [2024, 2025], ["a", "b"]):
            part = stats.loc[stats.year.eq(year)]
            for field, label, color, marker in fields:
                ax.plot(part.quintile, part[f"{field}_price_eur_mw"], label=label,
                        color=color, marker=marker, lw=1.7, markersize=6)
            labels = [f"Q{r.quintile}\n{r.load_lower_bound_mw:,.1f}–\n{r.load_upper_bound_mw:,.1f}\nn = {r.n:,}"
                      for r in part.itertuples(index=False)]
            ax.set_xticks(part.quintile, labels, fontsize=9)
            ax.set_title(f"({letter}) {year}  |  n = {part.n.sum():,}", loc="left", fontsize=12)
            ax.set(xlim=(.7, 5.3), ylim=(lower, upper + padding), xlabel="Norway actual total load (MW)")
            ax.grid(axis="y", alpha=.18)
            ax.grid(axis="x", visible=False)
            ax.spines[["top", "right"]].set_visible(False)
        axes[0].set_ylabel("mFRR CM Up capacity price (EUR/MW)")
        fig.suptitle("mFRR CM upward capacity price distribution by Norwegian load level, 2024–2025", fontsize=15, y=.98)
        subtitle = ("Common calendar window: 12 February–31 December in each year"
                    if window == "common_window" else
                    "All available paired hours: 2024 observations start in February; 2025 starts in January")
        fig.text(.5, .925, subtitle, ha="center", fontsize=11)
        fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", bbox_to_anchor=(.5, .9), ncol=4, frameon=False)
        if window != "common_window":
            fig.text(.5, .025,
                     "Quintiles are calculated independently for each year and window; group sizes are approximately equal.\n"
                     "All paired price observations are retained. MW boundaries rounded to 0.1; exact boundaries are in the CSV.\n"
                     "Descriptive comparison, not causation. Market conditions and market design differ between years.",
                     ha="center", fontsize=9)
        fig.tight_layout(rect=(0, .02 if window == "common_window" else .13, 1, .84), w_pad=2)
        for extension in ["png", "pdf"]:
            fig.savefig(figures / f"11_{stem}.{extension}", dpi=170, facecolor="white")
        plt.close(fig)
    return results


def mfrr_year_comparison(monthly, cfg):
    """En samlet pris-/volumfigur; gjenbruk eksisterende månedsmidler."""
    from matplotlib.lines import Line2D

    months = np.arange(1, 13)
    fig, axes = plt.subplots(2, 2, figsize=(12, 7), sharex=True, sharey="row")
    panel_titles = [["(a) Up capacity price", "(b) Down capacity price"],
                    ["(c) Up procured capacity", "(d) Down procured capacity"]]
    for column, product in enumerate(["mfrr_up", "mfrr_down"]):
        for row, field in enumerate(["mean_price_eur_mw", "mean_volume_mw"]):
            ax = axes[row, column]
            ax.set_title(panel_titles[row][column], fontsize=12, pad=10, loc="left")
            for year, color in [(2024, BLUE), (2025, ORANGE)]:
                part = monthly.loc[monthly['product'].eq(product) & monthly.year.eq(year)].set_index("month").reindex(months)
                # NaN beholdes: ingen linje til null ved manglende måneder.
                ax.plot(months, part[field], color=color, lw=1.8)
                complete = part.coverage.ge(cfg["monthly_min_coverage"]) & part[field].notna()
                incomplete = ~complete & part[field].notna()
                ax.scatter(months[complete], part.loc[complete, field], color=color, s=30, zorder=3)
                ax.scatter(months[incomplete], part.loc[incomplete, field], facecolors="white", edgecolors=color,
                           linewidths=1.6, s=42, zorder=4)
            ax.set_xlim(.7, 12.3)
            ax.set_xticks(months, ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
            ax.grid(axis="y", alpha=.2)
            ax.grid(axis="x", visible=False)
            ax.spines[["top", "right"]].set_visible(False)
    included = monthly.loc[monthly['product'].isin(["mfrr_up", "mfrr_down"])]
    for row, field in enumerate(["mean_price_eur_mw", "mean_volume_mw"]):
        maximum = included[field].max()
        axes[row, 0].set_ylim(0, maximum*1.08 if pd.notna(maximum) and maximum > 0 else 1)
    axes[0, 0].set_ylabel("Monthly mean capacity price\n(EUR/MW)", fontsize=10)
    axes[1, 0].set_ylabel("Monthly mean procured capacity\n(MW)", fontsize=10)
    fig.legend(handles=[Line2D([], [], color=BLUE, marker="o", label="2024"),
                        Line2D([], [], color=ORANGE, marker="o", label="2025")],
               loc="upper center", bbox_to_anchor=(.5, .92), ncol=2, frameon=False)
    fig.suptitle("mFRR CM capacity prices and procured volumes in NO2, 2024–2025", fontsize=15, y=.985)
    fig.text(.5, .02,
             f"Monthly means of available hourly data. Open markers: coverage below {cfg['monthly_min_coverage']:.0%}.\n"
             "Daily mFRR CM starts in February 2024; January 2024 has no data. Missing hours are not filled.",
             ha="center", fontsize=9)
    fig.tight_layout(rect=(0, .09, 1, .88), h_pad=2, w_pad=2)
    folder = OUTPUT / "figures" / "meeting"
    folder.mkdir(parents=True, exist_ok=True)
    for extension in ["png", "pdf"]:
        fig.savefig(folder / f"09_mfrr_up_down_price_volume_2024_2025.{extension}", dpi=170, facecolor="white")
    plt.close(fig)


def no2_load_capacity_overview(day_ahead=False):
    """Nye figurer fra lokal timefil; interpolering gjelder kun timevisningen."""
    from .hourly_data import PROCESSED
    table = pd.read_csv(PROCESSED / "combined_hourly_2024_2025.csv", index_col="time_utc")
    table.index = pd.to_datetime(table.index, utc=True)
    driver = "da_price_no2_eur_mwh" if day_ahead else "load_actual_no2_mw"
    driver_label = "NO2 day-ahead price" if day_ahead else "NO2 actual load"
    figure_subject = "NO2 day-ahead price" if day_ahead else "NO2 load"
    prefix = "14_no2_day_ahead" if day_ahead else "13_no2_load"
    columns = [driver, "mfrr_up_price_eur_mw", "mfrr_up_volume_mw"]
    original = table.loc[table.index.tz_convert(TZ).year == 2025, columns].copy()
    if original.index.has_duplicates:
        raise ValueError("Dupliserte tidsstempler i timefilen.")
    index = pd.date_range(pd.Timestamp("2025-01-01", tz=TZ),
                          pd.Timestamp("2026-01-01", tz=TZ), freq="h", inclusive="left").tz_convert("UTC")
    original = original.reindex(index)
    for column in columns[1:]:
        _, stats = paired_statistics(original[columns[0]], original[column])
        print(f"{driver_label} vs {column}: Pearson r = {stats['pearson_r']:.6f}; "
              f"Spearman rho = {stats['spearman_rho']:.6f}; n = {stats['n']}")
    hourly = original.interpolate(method="time", limit_area="inside")
    daily = original.apply(daily_display)
    print("Missing original hourly observations:", original.isna().sum().to_dict())
    print("Interpolated for hourly display only:", (original.isna() & hourly.notna()).sum().to_dict())
    print("Daily means require 100% of original hours per series/local day (23/24/25 hours).")
    print("Valid daily means:", daily.notna().sum().to_dict())
    labels = [f"{driver_label} [{'EUR/MWh' if day_ahead else 'MW'}]", "mFRR CM Up capacity price\n[EUR/MW]",
              "mFRR CM Up procured capacity\n[MW]"]
    for name, frame, title, note in [
        ("hourly", hourly.tz_convert(TZ), "Hourly observations",
         "Source: ENTSO-E. Missing interior hours linearly interpolated for display only; observed price spikes retained."),
        # Fyll hull mellom gyldige døgnmidler kun i figuren, ikke i grunnlaget.
        ("daily", daily.interpolate(method="time", limit_area="inside"), "Daily means",
         "Source: ENTSO-E")
    ]:
        fig, axes = plt.subplots(3, 1, figsize=(13, 9), sharex=True)
        for ax, column, label, color in zip(axes, columns, labels, ["#176b87", "#82449b", "#26956b"]):
            ax.plot(frame.index, frame[column], color=color, lw=.65 if name == "hourly" else 1.2)
            ax.set_ylabel(label, fontsize=9)
            ax.grid(alpha=.2)
            ax.spines[["top", "right"]].set_visible(False)
        axes[0].set_title(f"{figure_subject} and mFRR CM upward capacity, 2025 — {title}")
        axes[-1].set_xlim(index[0], index[-1])
        axes[-1].xaxis.set_major_locator(mdates.MonthLocator(tz=TZ))
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=TZ))
        axes[-1].set_xlabel("Month")
        fig.text(.5, .015, note, ha="center", fontsize=9)
        fig.tight_layout(rect=(0, .045, 1, 1))
        folder = OUTPUT / "figures" / "meeting"
        folder.mkdir(parents=True, exist_ok=True)
        for extension in ["png", "pdf"]:
            fig.savefig(folder / f"{prefix}_mfrr_up_2025_{name}.{extension}", dpi=170)
        plt.close(fig)


def national_mfrr_figure(monthly):
    """Nasjonale Statnett-beløp: Up nederst, Down stablet over."""
    values = monthly.pivot(index="month", columns="direction", values="procurement_value_million_eur")
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.bar(values.index, values.Up, color="#194F78", label="Upward regulation")
    ax.bar(values.index, values.Down, bottom=values.Up, color="#9CCAE1", label="Downward regulation")
    ax.set_xticks(range(1, 13), ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    ax.set(xlabel="Month", ylabel="Estimated procurement cost [million EUR]")
    ax.grid(axis="y", alpha=.18)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    save(fig, "meeting/12_statnett_national_mfrr_procurement_2025",
         "Estimated mFRR CM procurement cost in Norway, 2025",
         "Source: Statnett")


def day_ahead_capacity_boxplot():
    """Prisfordeling etter day-ahead-kvintiler; originale timepar uten interpolering."""
    from .hourly_data import PROCESSED
    table = pd.read_csv(PROCESSED / "combined_hourly_2024_2025.csv", index_col="time_utc")
    table.index = pd.to_datetime(table.index, utc=True)
    current = table.loc[table.index.tz_convert(TZ).year == 2025]
    if current.index.has_duplicates:
        raise ValueError("Dupliserte timeobservasjoner.")
    pair, correlations = paired_statistics(current.da_price_no2_eur_mwh, current.mfrr_up_price_eur_mw)
    groups, edges = pd.qcut(pair.x, 5, labels=False, retbins=True)
    rows, samples = [], []
    for group in range(5):
        part = pair.loc[groups.eq(group)]
        samples.append(part.y.to_numpy())
        rows.append(dict(quintile=f"Q{group+1}", n=len(part),
            day_ahead_min_eur_mwh=part.x.min(), day_ahead_median_eur_mwh=part.x.median(),
            day_ahead_max_eur_mwh=part.x.max(),
            capacity_price_mean_eur_mw=part.y.mean(), capacity_price_median_eur_mw=part.y.median(),
            capacity_price_p25_eur_mw=part.y.quantile(.25), capacity_price_p75_eur_mw=part.y.quantile(.75),
            day_ahead_lower_bound_eur_mwh=edges[group], day_ahead_upper_bound_eur_mwh=edges[group+1]))
    summary = pd.DataFrame(rows)
    folder = OUTPUT / "tables"
    folder.mkdir(parents=True, exist_ok=True)
    summary.to_csv(folder / "no2_day_ahead_quintiles_mfrr_up_2025.csv", index=False)
    print(summary.to_string(index=False))
    print(f"Original hourly pairs: Pearson r = {correlations['pearson_r']:.6f}; "
          f"Spearman rho = {correlations['spearman_rho']:.6f}; n = {correlations['n']}")
    fig, ax = plt.subplots(figsize=(11, 7))
    ax.boxplot(samples, positions=range(1, 6), widths=.5, whis=1.5, showfliers=True,
               patch_artist=True, boxprops=dict(facecolor="#9CCAE1", edgecolor=BLUE),
               medianprops=dict(color="#b56838", linewidth=1.8),
               whiskerprops=dict(color=BLUE), capprops=dict(color=BLUE),
               flierprops=dict(marker="o", markersize=3, markerfacecolor=BLUE,
                               markeredgecolor=BLUE, alpha=.4))
    ax.set_xticks(range(1, 6), ["Q1 (lowest)", "Q2", "Q3", "Q4", "Q5 (highest)"])
    ax.set(xlabel="NO2 day-ahead price quintile", ylabel="mFRR CM Up capacity price [EUR/MW]")
    ax.grid(axis="y", alpha=.18)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "meeting/15_no2_day_ahead_quintiles_mfrr_up_boxplot_2025",
         "mFRR CM Up capacity prices by NO2 day-ahead price quintile, 2025",
         "Source: ENTSO-E. Original paired hourly observations; all outliers shown.\n"
         "Boxes: 25th–75th percentiles; line: median; whiskers: within 1.5 × IQR. Equal prices stay in the same group.")
    return summary


def seasonal_price_comparison():
    """Ukesvise z-skårer og separat 30-dagers korrelasjon fra originale timer."""
    from .hourly_data import PROCESSED
    table = pd.read_csv(PROCESSED / "combined_hourly_2024_2025.csv", index_col="time_utc")
    table.index = pd.to_datetime(table.index, utc=True)
    start, end = pd.Timestamp("2025-01-01", tz=TZ), pd.Timestamp("2026-01-01", tz=TZ)
    columns = ["da_price_no2_eur_mwh", "mfrr_up_price_eur_mw"]
    hourly = table.loc[(table.index >= start) & (table.index < end), columns]
    if hourly.index.has_duplicates:
        raise ValueError("Dupliserte timeobservasjoner.")
    hourly = hourly.reindex(pd.date_range(start, end, freq="h", inclusive="left").tz_convert("UTC"))
    hourly = hourly.replace([np.inf, -np.inf], np.nan)
    _, stats = paired_statistics(hourly[columns[0]], hourly[columns[1]])
    print(f"Full-year original hourly pairs: Pearson r = {stats['pearson_r']:.6f}; "
          f"Spearman rho = {stats['spearman_rho']:.6f}; n = {stats['n']}")
    local = hourly.tz_convert(TZ)
    rule = dict(rule="W-MON", label="left", closed="left")
    weekly = local.resample(**rule).mean()
    counts = local.resample(**rule).count()
    expected = pd.Series(((weekly.index + pd.DateOffset(weeks=1)).tz_convert("UTC") -
                          weekly.index.tz_convert("UTC")).total_seconds()/3600, index=weekly.index)
    complete = local.resample(**rule).size().eq(expected)
    coverage = counts.div(expected, axis=0)
    weekly = weekly.where(coverage >= .95).where(complete, axis=0)
    # Separat standardisering over alle gyldige ukesmidler i hver serie.
    standard_deviation = weekly.std(ddof=0)
    zscore = (weekly-weekly.mean())/standard_deviation.where(standard_deviation.gt(0))
    # Trailing 30 * 24 hours, never weekly values; incomplete pairs masked together.
    paired = hourly.where(hourly.notna().all(axis=1), axis=0)
    rolling_n = paired[columns[0]].rolling("30D", min_periods=1).count()
    rolling = paired[columns[0]].rolling("30D", min_periods=684).corr(paired[columns[1]])
    full_window = hourly.index >= hourly.index[0] + pd.Timedelta(hours=719)
    rolling = rolling.where(full_window & rolling_n.ge(684)).replace([np.inf, -np.inf], np.nan)
    folder = OUTPUT / "tables"
    folder.mkdir(parents=True, exist_ok=True)
    audit = weekly.add_suffix("_weekly_mean").join(zscore.add_suffix("_zscore")).join(coverage.add_suffix("_coverage"))
    audit["complete_calendar_week"] = complete
    audit.to_csv(folder / "seasonal_prices_2025_weekly.csv", index_label="week_start_local")
    pd.DataFrame({"pearson_r": rolling, "paired_hours": rolling_n, "full_30_day_window": full_window}).to_csv(
        folder / "seasonal_prices_2025_rolling.csv", index_label="time_utc")
    print("Valid weekly means:", weekly.notna().sum().to_dict())
    print("Weekly z-score: separate series means and population standard deviations (ddof=0).")
    print("Monday–Sunday local weeks wholly inside 2025; >=95% coverage per series, DST-aware; no interpolation.")
    print("Rolling Pearson: original hourly pairs, trailing 720 hours, >=684 pairs; full window required.")
    for experimental in [False, True]:
        fig, axes = plt.subplots(2 if experimental else 1, 1, figsize=(13, 8 if experimental else 5),
                                 sharex=True, squeeze=False)
        ax = axes[0, 0]
        for column, label, color in zip(columns, ["NO2 day-ahead price", "mFRR CM Up capacity price"], ["#176b87", "#82449b"]):
            ax.plot(zscore.index, zscore[column], color=color, label=label, lw=1.5, marker=".")
        ax.axhline(0, color="#777777", lw=.8, ls="--")
        ax.set_ylabel("Standardized weekly price (z-score)")
        ax.set_title("Weekly price patterns in NO2, 2025")
        ax.legend(frameon=False)
        if experimental:
            lower = axes[1, 0]
            lower.plot(rolling.index.tz_convert(TZ), rolling, color="#286887", lw=1.1)
            lower.axhline(0, color="#777777", lw=.8, ls="--")
            lower.set_title("30-day rolling Pearson correlation", loc="left", fontsize=11)
            lower.set_ylabel("Pearson r")
            lower.set_ylim(-1, 1)
        for axis in axes.flat:
            axis.grid(alpha=.2)
            axis.spines[["top", "right"]].set_visible(False)
        bottom = axes[-1, 0]
        bottom.set_xlim(start, end-pd.Timedelta(hours=1))
        bottom.xaxis.set_major_locator(mdates.MonthLocator(tz=TZ))
        bottom.xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=TZ))
        bottom.set_xlabel("Month")
        note = "Source: ENTSO-E. Complete calendar weeks; ≥95% hourly coverage. Separate weekly z-scores (population SD); no interpolation."
        if experimental:
            note += "\nLower panel: original hourly pairs; trailing 30 days, ≥684 of 720 paired hours; full window required."
        fig.text(.5, .012, note, ha="center", fontsize=8)
        fig.tight_layout(rect=(0, .075 if experimental else .06, 1, 1))
        suffix = "with_rolling" if experimental else "weekly"
        for extension in ["png", "pdf"]:
            fig.savefig(OUTPUT / "figures" / "meeting" / f"16_no2_seasonal_prices_2025_{suffix}.{extension}", dpi=170)
        plt.close(fig)
