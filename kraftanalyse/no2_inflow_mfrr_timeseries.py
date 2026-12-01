"""Plot observed weekly NO2 inflow, mFRR capacity prices and volumes for 2025."""

import matplotlib.dates as mdates
import pandas as pd

from .no2_mfrr_afrr_comparison import OUT, ROOT, SOURCE, TZ, plt, style


def run():
    inflow = pd.read_csv(ROOT / "Data/processed/nve_hydrology_no2_2025.csv")
    reserve = pd.read_csv(SOURCE)
    inflow.index = pd.to_datetime(inflow["week_start_utc"], utc=True).dt.tz_convert(TZ)
    reserve.index = pd.to_datetime(reserve["week_start"], utc=True).dt.tz_convert(TZ)
    columns = ["mfrr_up_price", "mfrr_down_price",
               "mfrr_up_procured_volume", "mfrr_down_procured_volume"]
    weekly = inflow[["useful_inflow_gwh"]].join(
        reserve[columns], how="left", validate="one_to_one"
    ).sort_index()

    with plt.rc_context({"font.size": 10, "pdf.fonttype": 42}):
        fig, axes = plt.subplots(3, 1, figsize=(9, 6.5), sharex=True,
                                 layout="constrained")
        axes[0].plot(weekly.index, weekly["useful_inflow_gwh"],
                     color="#19806A", linewidth=1.6)
        axes[0].set(ylabel="GWh/week", title="")
        axes[0].set_title("(a) Usable inflow", loc="left")
        panels = [
            ("price", "(b) mFRR capacity price", "EUR/MW/h"),
            ("procured_volume", "(c) Procured mFRR capacity", "MW"),
        ]
        for ax, (field, title, unit) in zip(axes[1:], panels):
            for direction, color in (("up", "#286887"), ("down", "#B56838")):
                ax.plot(weekly.index, weekly[f"mfrr_{direction}_{field}"],
                        color=color, linewidth=1.5, label=f"mFRR CM {direction.title()}")
            ax.set_title(title, loc="left")
            ax.set_ylabel(unit)

        axes[1].legend(loc="upper right", ncol=2, frameon=False)
        for ax in axes:
            style(ax)
            ax.set_axisbelow(True)
        axes[-1].xaxis.set_major_locator(mdates.MonthLocator(tz=TZ))
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b", tz=TZ))
        axes[-1].set_xlim(weekly.index.min(), weekly.index.max() + pd.Timedelta(days=3))
        for suffix in ("pdf", "png"):
            path = OUT / f"figure_no2_inflow_mfrr_price_volume_timeseries_2025.{suffix}"
            temporary = path.with_suffix(f".tmp.{suffix}")
            fig.savefig(temporary, dpi=300)
            temporary.replace(path)
        plt.close(fig)


if __name__ == "__main__":
    run()
