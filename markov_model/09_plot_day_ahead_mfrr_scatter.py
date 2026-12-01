"""Plot the weekly observations used in the 2025 reserve price regressions."""
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def main():
    output = Path(__file__).resolve().parents[1] / "outputs" / "markov"
    weekly = pd.read_csv(output / "historical_weekly_mfrr_prices.csv")
    annual = weekly.loc[weekly["year"].eq(2025)]
    with plt.rc_context({"font.size": 10, "pdf.fonttype": 42}):
        fig, axes = plt.subplots(
            1, 2, figsize=(8.8, 3.7), sharex=True, layout="constrained"
        )
        for ax, direction, color in zip(axes, ("up", "down"), ("#2166AC", "#B35806")):
            energy, reserve = f"energy_{direction}", f"reserve_{direction}"
            pairs = annual.loc[annual[f"valid_{direction}"], [energy, reserve]].dropna()
            r = pairs[energy].corr(pairs[reserve])
            ax.scatter(pairs[energy], pairs[reserve], s=28, color=color, alpha=0.8)
            ax.set_title(f"mFRR CM {direction.title()}", loc="left")
            ax.text(0.97, 0.96, f"Pearson r = {r:.3f}  |  n = {len(pairs)}",
                    transform=ax.transAxes, ha="right", va="top", fontsize=9,
                    bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.9})
            ax.set_axisbelow(True)
            ax.grid(alpha=0.2)
            ax.spines[["top", "right"]].set_visible(False)
            print(f"{direction}: n = {len(pairs)}, Pearson r = {r:.6f}")
        fig.supxlabel("NO2 day-ahead price (EUR/MWh)", fontsize=10)
        fig.supylabel("mFRR capacity price (EUR/MW/h)", fontsize=10)
        for suffix in ("pdf", "png"):
            path = output / f"no2_day_ahead_mfrr_weekly_scatter_2025.{suffix}"
            temporary = path.with_suffix(f".tmp.{suffix}")
            fig.savefig(temporary, dpi=300)
            temporary.replace(path)
        plt.close(fig)


if __name__ == "__main__":
    main()
