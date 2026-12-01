"""Compare observed weekly NO2 usable inflow and mFRR capacity prices."""

import pandas as pd

from .no2_mfrr_afrr_comparison import OUT, ROOT, SOURCE, plt, style
from .process_local_sources_2025 import nve_frame


def run():
    raw = pd.read_excel(ROOT / "Data/raw/nve/hydrologiske_data_week37.xlsx",
                        sheet_name="Export")
    years = [(2024, "2024", "#286887"), (2025, "2025", "#b56838"),
             (2026, "2026 partial", "#239b76")]
    inflow = pd.concat([nve_frame(raw, year) for year, _, _ in years],
                       ignore_index=True)
    reserve = pd.read_csv(SOURCE)
    inflow["week_start"] = pd.to_datetime(inflow["week_start_utc"], utc=True)
    reserve["week_start"] = pd.to_datetime(reserve["week_start"], utc=True)
    data = inflow[["week_start", "year", "useful_inflow_gwh"]].merge(
        reserve[["week_start", "mfrr_up_price", "mfrr_down_price"]],
        on="week_start", validate="one_to_one",
    )

    with plt.rc_context({"font.size": 10, "pdf.fonttype": 42}):
        fig, axes = plt.subplots(
            1, 2, figsize=(8.8, 3.7), sharex=True, layout="constrained"
        )
        for ax, direction in zip(axes, ("up", "down")):
            price = f"mfrr_{direction}_price"
            pairs = data[["year", "useful_inflow_gwh", price]].dropna()
            x, y = pairs["useful_inflow_gwh"], pairs[price]
            r = x.corr(y)
            rho = x.rank().corr(y.rank())
            for year, label, color in years:
                sub = pairs.loc[pairs["year"].eq(year)]
                ax.scatter(sub["useful_inflow_gwh"], sub[price], s=24,
                           color=color, alpha=0.75, label=label)
                annual_r = sub["useful_inflow_gwh"].corr(sub[price])
                print(f"{direction} {year}: n = {len(sub)}, Pearson r = {annual_r:.3f}")
            ax.margins(y=0.18)
            ax.set_title(f"mFRR CM {direction.title()}", loc="left")
            ax.text(0.03, 0.96, f"r = {r:.3f} | ρ = {rho:.3f} | n = {len(pairs)}",
                    transform=ax.transAxes, ha="left", va="top", fontsize=8,
                    bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.9})
            ax.legend(loc="upper right", fontsize=8)
            ax.set_axisbelow(True)
            style(ax)
            print(f"{direction}: n = {len(pairs)}, Pearson r = {r:.6f}")

        fig.supxlabel("Weekly usable inflow in NO2 (GWh/week)", fontsize=10)
        fig.supylabel("mFRR capacity price (EUR/MW/h)", fontsize=10)
        for suffix in ("pdf", "png"):
            path = OUT / f"figure_no2_inflow_mfrr_scatter_2024_2026.{suffix}"
            temporary = path.with_suffix(f".tmp.{suffix}")
            fig.savefig(temporary, dpi=300)
            temporary.replace(path)
        plt.close(fig)


if __name__ == "__main__":
    run()
