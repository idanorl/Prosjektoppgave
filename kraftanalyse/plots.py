"""Forklarende figurer med synlige enheter, fortegn og datagrunnlag."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import numpy as np
import pandas as pd

BLUE, ORANGE = "#176b87", "#d87526"
MONTHS = ["jan", "feb", "mar", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "des"]


def month_axis(ax, tz):
    ax.xaxis.set_major_locator(mdates.MonthLocator(tz=tz))
    def label(value, position):
        date = mdates.num2date(value, tz=tz)
        return f"{MONTHS[date.month-1]} {date.year % 100:02d}"
    ax.xaxis.set_major_formatter(FuncFormatter(label))
    ax.tick_params(axis="x", rotation=40)


def save(fig, folder, name, title, note):
    fig.suptitle(title, fontsize=16, y=.99)
    fig.text(.5, .015, note, ha="center", fontsize=9)
    for ax in fig.axes:
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(rect=(0, .045, 1, .95))
    for extension in ["png", "pdf"]:
        fig.savefig(folder / f"{name}.{extension}", dpi=160)
    plt.close(fig)


def no_data(ax, message="Ingen sammenlignbare data"):
    ax.text(.5, .5, message, transform=ax.transAxes, ha="center", va="center")


def forecast_plot(df, name, cfg, folder):
    actual, forecast = f"{name}_actual_MW", f"{name}_forecast_MW"
    if not {actual, forecast} <= set(df):
        return
    local = df[[actual, forecast]].tz_convert(cfg["timezone"])
    daily = local.resample("D").mean().where(local.notna().resample("D").mean() >= .9)
    pairs = local.dropna()
    error = pairs[actual] - pairs[forecast]
    display = {"load": "Last", "wind": "Landbasert vind", "solar": "Sol"}[name]
    fig, axs = plt.subplots(2, 2, figsize=(14, 9))
    ax = axs[0, 0]
    for column, label, color in [(actual, "Faktisk", BLUE), (forecast, "Dagen før", ORANGE)]:
        ax.plot(daily.index, daily[column], label=label, color=color, lw=1.2, alpha=.8)
    ax.set(title="Døgnmiddel gjennom perioden", ylabel="MW")
    month_axis(ax, local.index.tz)
    ax.legend()
    ax = axs[0, 1]
    if len(pairs):
        hb = ax.hexbin(pairs[forecast], pairs[actual], gridsize=45, mincnt=1, cmap="Blues")
        low, high = pairs.min().min(), pairs.max().max()
        ax.plot([low, high], [low, high], ls="--", color=ORANGE, label="Perfekt prognose")
        fig.colorbar(hb, ax=ax, label="Antall intervaller")
    else:
        no_data(ax)
    ax.set(title="Hvor godt treffer prognosen?", xlabel="Prognose (MW)", ylabel="Faktisk (MW)")
    ax = axs[1, 0]
    if len(error):
        ax.hist(error, bins=60, color=BLUE)
        ax.axvline(0, color="black", lw=1)
        ax.text(.98, .95, f"MAE {error.abs().mean():.1f} MW\nBias {error.mean():+.1f} MW\nn = {len(error):,}", ha="right", va="top", transform=ax.transAxes)
    else:
        no_data(ax)
    ax.set(title="Uventet last/produksjon", xlabel="Faktisk − prognose (MW)", ylabel="Antall intervaller")
    ax = axs[1, 1]
    for weekend, label, color in [(False, "Hverdager", BLUE), (True, "Helg", ORANGE)]:
        values = error[(error.index.dayofweek >= 5) == weekend].abs()
        profile = values.groupby(values.index.hour).mean().reindex(range(24))
        ax.plot(profile.index, profile, marker=".", label=label, color=color)
    ax.set(title="Når er den absolutte feilen størst?", xlabel="Klokkeslett (norsk tid)", ylabel="Gjennomsnittlig |feil| (MW)", xticks=range(0, 24, 3))
    ax.legend()
    for ax in axs.flat:
        ax.grid(axis="y", alpha=.15)
    save(fig, folder, f"01_{name}", f"NO2 · {display}: forventet og realisert",
         "ENTSO-E · Faktisk − prognose · Kun komplette intervaller · Prognosefeil er ikke målt reserveaktivering")


def system_plot(df, cfg, folder):
    fig, axs = plt.subplots(3, 1, figsize=(14, 10), sharex=True)
    daily = df.select_dtypes(include="number").tz_convert(cfg["timezone"]).resample("D").mean()
    coverage = df.select_dtypes(include="number").tz_convert(cfg["timezone"]).notna().resample("D").mean()
    daily = daily.where(coverage >= .9)
    for column, label in [("load_actual_MW", "Last"), ("wind_actual_MW", "Landvind"), ("residual_load_onshore_MW", "Last minus landvind")]:
        if column in daily:
            axs[0].plot(daily.index, daily[column], label=label)
    axs[0].set(title="Last og landbasert vind – døgnmiddel", ylabel="MW")
    if axs[0].lines:
        axs[0].legend(ncol=3)
    for border in cfg["borders"]:
        column = f"net_import_{border}_MW"
        if column in daily:
            axs[1].plot(daily.index, daily[column], label=f"Netto fra {border} til NO2")
    axs[1].axhline(0, color="black", lw=.8)
    axs[1].set(title="Fysisk nettoflyt på valgte forbindelser: + import / − eksport", ylabel="MW")
    if cfg["borders"]:
        axs[1].legend()
    if "da_price_EUR_MWh" in daily:
        axs[2].plot(daily.index, daily.da_price_EUR_MWh, color=ORANGE)
    axs[2].set(title="Døgnmarkedspris – døgnmiddel", ylabel="EUR/MWh")
    month_axis(axs[2], daily.index.tz)
    for ax in axs:
        ax.grid(alpha=.15)
    save(fig, folder, "02_system_state", "NO2 · Systemtilstand gjennom perioden",
         "ENTSO-E · Valgte forbindelser er ikke nødvendigvis hele områdets utveksling · Pris er døgnmarkedspris")


def quality_plot(monthly, catalog, cfg, folder):
    columns = [c for c in catalog.variable if c in monthly]
    if not columns:
        return
    fig, ax = plt.subplots(figsize=(14, max(4, .5 * len(columns) + 2)))
    im = ax.imshow(monthly[columns].T, vmin=0, vmax=100, cmap="YlGn", aspect="auto")
    ax.set_yticks(range(len(columns)), columns)
    ax.set_xticks(range(len(monthly)), [f"{MONTHS[t.month-1]} {t.year % 100:02d}" for t in monthly.index], rotation=40)
    for i, col in enumerate(columns):
        for j, value in enumerate(monthly[col]):
            ax.text(j, i, f"{value:.0f}", ha="center", va="center", fontsize=8,
                    color="white" if value > 75 else "black")
    fig.colorbar(im, ax=ax, label="Datadekning (%)")
    save(fig, folder, "00_data_quality", "Datakvalitet · Hvor mye kan analysen faktisk bruke?",
         "100 = alle forventede intervaller i analyseperioden · 0 = ingen komplette intervaller · Ingen nullfylling")


def conditional_plot(summary, target_label, folder):
    if summary.empty:
        return
    names = [n for n in ["wind_forecast_MW", "load_forecast_MW", "flow_state", "reservoir_deviation_z", "expected_state", "abs_wind_error_MW"] if n in set(summary.scenario_variable)]
    if not names:
        return
    labels = {"wind_forecast_MW": "Forventet landvind", "load_forecast_MW": "Forventet last",
              "flow_state": "Flyt på valgte forbindelser", "reservoir_deviation_z": "Sesongjustert magasintilstand",
              "expected_state": "Kombinert forventet tilstand", "abs_wind_error_MW": "Absolutt vindprognosefeil"}
    fig, axs = plt.subplots((len(names) + 1) // 2, 2, figsize=(14, 3.5 * ((len(names) + 1) // 2)), squeeze=False)
    for ax, name in zip(axs.flat, names):
        part = summary.loc[(summary.scenario_variable == name) & summary.sufficient].copy()
        if part.empty:
            no_data(ax, "For få observasjoner i gruppene")
            continue
        order = {"lav": 0, "middels": 1, "høy": 2}
        part = part.iloc[np.argsort([order.get(g, 1) for g in part.group])]
        x = np.arange(len(part))
        ax.vlines(x, part.p10, part.p90, color=BLUE, lw=5, alpha=.45)
        ax.scatter(x, part["median"], color=BLUE, s=45, zorder=3)
        ax.set_xticks(x, [f"{g}\n{h:.0f} timer" for g, h in zip(part.group, part.hours)])
        ax.set(title=labels[name], ylabel=target_label)
        if len(part) < 2:
            ax.text(.98, .95, "Bare én gruppe har nok data", ha="right", va="top", transform=ax.transAxes, fontsize=9)
        ax.grid(axis="y", alpha=.2)
    for ax in list(axs.flat)[len(names):]:
        ax.set_visible(False)
    save(fig, folder, "03_conditional_distributions", f"Hvordan varierer {target_label} med systemtilstanden?",
         "Punkt = median · Strek = 10.–90. persentil (ikke konfidensintervall) · Testperioden · Samvariasjon, ikke årsak")


def reserve_plot(metrics, predictions, info, folder):
    if metrics.empty:
        return
    fig, axs = plt.subplots(1, 2, figsize=(14, 5))
    axs[0].bar(metrics.model, metrics.MAE, color=["#888888", BLUE, ORANGE])
    axs[0].tick_params(axis="x", rotation=20)
    axs[0].set(title="Feil i siste del av perioden", ylabel=f"MAE ({info['unit']})")
    daily = predictions.resample("D").mean()
    for column in ["actual", "expected_state", "expected_plus_realised"]:
        axs[1].plot(daily.index, daily[column], label=column)
    axs[1].legend(fontsize=8)
    axs[1].set(title="Døgnmiddel i testperioden", ylabel=info["unit"])
    save(fig, folder, "04_reserve_baseline", f"{info['product']} · {info['stage']} · {info['direction']} · {info['metric']}",
         "Kronologisk split · Samme testobservasjoner for alle modeller · Retrospektiv forklaring, ikke operativ prognose")
