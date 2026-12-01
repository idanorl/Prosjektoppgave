"""Compare mFRR and aFRR prices side by side for each direction."""
import matplotlib.dates as mdates
import pandas as pd

from .no2_mfrr_afrr_comparison import END, SOURCE, START, TZ, plt, style


def run():
    frame = pd.read_csv(SOURCE)
    frame.index = pd.to_datetime(frame.pop("week_start"), utc=True).dt.tz_convert(TZ)

    with plt.rc_context({"font.size": 11, "pdf.fonttype": 42}):
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharex=True, sharey=True)
        for ax, direction in zip(axes, ("up", "down")):
            columns = [f"{product}_{direction}_price" for product in ("mfrr", "afrr")]
            # Match the display series in the individual figures.
            display = (
                frame[columns].dropna().reindex(frame.index)
                .interpolate(method="time", limit_area="inside")
            )
            for col, label, color in zip(columns, ("mFRR", "aFRR"), ("#286887", "#b56838")):
                ax.plot(display.index, display[col], label=label, color=color, lw=1.6)
            ax.set_title(f"CM {direction.title()}", loc="left")
            style(ax)

        axes[0].set(xlim=(START, END), ylabel="Capacity price (EUR/MW/h)")
        axes[0].xaxis.set_major_locator(mdates.MonthLocator(bymonth=[3, 9], tz=TZ))
        axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y", tz=TZ))
        handles, labels = axes[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="upper center", ncol=2,
                   frameon=False, bbox_to_anchor=(0.5, 0.90))
        fig.suptitle("Weekly mFRR and aFRR capacity prices in NO2, 2024–2026")
        fig.tight_layout(rect=(0, 0, 1, 0.80))
        for suffix in ("pdf", "png"):
            path = SOURCE.parent / f"figure_no2_mfrr_afrr_up_down_timeseries_2024_2026.{suffix}"
            temporary = path.with_suffix(f".tmp.{suffix}")
            fig.savefig(temporary, dpi=300)
            temporary.replace(path)
        plt.close(fig)


if __name__ == "__main__":
    run()
