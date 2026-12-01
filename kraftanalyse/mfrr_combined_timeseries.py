"""Plot combined weekly mFRR and aFRR figures with display-only gap bridges."""
import matplotlib.dates as mdates
import pandas as pd

from .reserve_price_volume_timeseries import OUT, SOURCE, TZ, bridges, plt


def plot_product(data, product, label):
    fields = [
        ("price", "Capacity price (EUR/MW/h)", "#155b59"),
        ("procured_volume", "Procured capacity (MW)", "#426782"),
    ]
    columns = [f"{product}_{direction}_{field}" for direction in ("up", "down")
               for field, _, _ in fields]
    data = data.loc[:, columns]
    data = data.loc[data.first_valid_index():data.last_valid_index()]
    blocked = [pd.Timestamp("2025-02-12", tz=TZ)] if product == "mfrr" else []

    with plt.rc_context({"font.size": 10, "pdf.fonttype": 42}):
        fig, axes = plt.subplots(
            2, 2, figsize=(10, 5.5), sharex=True, sharey="row",
            layout="constrained",
        )
        for col, direction in enumerate(("up", "down")):
            axes[0, col].set_title(f"{label} CM {direction.title()}", loc="left")
            for row, (field, ylabel, color) in enumerate(fields):
                ax = axes[row, col]
                series = data[f"{product}_{direction}_{field}"]
                ax.plot(series.index, series, color=color, linewidth=1.4)
                for segment in bridges(series, blocked):
                    ax.plot(segment.index, segment, color=color, linewidth=1.4,
                            linestyle="-")
                for year in (2025, 2026):
                    ax.axvline(pd.Timestamp(f"{year}-01-01", tz=TZ),
                               color="0.65", linestyle=":", linewidth=0.8)
                ax.grid(axis="y", alpha=0.22)
                ax.set_axisbelow(True)
                ax.spines[["top", "right"]].set_visible(False)
                if col == 0:
                    ax.set_ylabel(ylabel)

        axes[-1, 0].xaxis.set_major_locator(
            mdates.MonthLocator(bymonth=[3, 7, 11], tz=TZ)
        )
        axes[-1, 0].xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y", tz=TZ))
        axes[-1, 0].set_xlim(data.index.min(), data.index.max() + pd.Timedelta(days=3))
        fig.suptitle(f"Weekly {label} capacity prices and procured volumes in NO2")
        for suffix in ("pdf", "png"):
            path = OUT / f"{product}_up_down_price_volume_weekly_2024_2026.{suffix}"
            temporary = path.with_suffix(f".tmp.{suffix}")
            fig.savefig(temporary, dpi=300)
            temporary.replace(path)
        plt.close(fig)


def run():
    data = pd.read_csv(SOURCE)
    data.index = pd.to_datetime(data.pop("week_start"), utc=True).dt.tz_convert(TZ)
    for product, label in (("mfrr", "mFRR"), ("afrr", "aFRR")):
        plot_product(data, product, label)


if __name__ == "__main__":
    run()
