"""Show the size and range of the weekly node price corrections."""
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def main():
    output = Path(__file__).resolve().parents[1] / "outputs" / "markov"
    nodes = pd.read_csv(output / "mfrr_node_dependent_prices_2025.csv")
    weights = nodes.groupby("week")["n_scenarios"].sum()
    with plt.rc_context({"font.size": 10, "pdf.fonttype": 42}):
        fig, axes = plt.subplots(2, 1, figsize=(9, 5.5), sharex=True,
                                 sharey=True, layout="constrained")
        for ax, direction, color in zip(axes, ("up", "down"), ("#2166AC", "#B35806")):
            delta = nodes[f"mfrr_{direction}_correction"]
            bounds = delta.groupby(nodes["week"]).agg(["min", "max"])
            weighted_abs = (delta.abs() * nodes["n_scenarios"]).groupby(nodes["week"]).sum()
            mean_abs = weighted_abs / weights
            ax.vlines(bounds.index, bounds["min"], bounds["max"], color=color,
                      alpha=0.42, linewidth=1.9, label="Range of node corrections")
            ax.axhline(0, color="0.4", linewidth=0.9, label="Fixed weekly reference")
            ax.plot(mean_abs.index, mean_abs, "o", color=color, markersize=3.5,
                    label="Scenario-weighted mean absolute correction")
            ax.set_title(f"mFRR CM {direction.title()}", loc="left")
            ax.set_axisbelow(True)
            ax.grid(axis="y", alpha=0.2)
            ax.spines[["top", "right"]].set_visible(False)
            print(f"{direction}: median weekly mean absolute correction = "
                  f"{mean_abs.median():.2f} EUR/MW/h")
        handles, labels = axes[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="outside upper center", ncol=3,
                   frameon=False, fontsize=8.5)
        axes[-1].set(xlabel="Model week", xlim=(0.5, 52.5),
                     xticks=[1, 10, 20, 30, 40, 52])
        fig.supylabel("Difference from weekly reference (EUR/MW/h)")
        for suffix in ("pdf", "png"):
            path = output / f"mfrr_weekly_price_deviations.{suffix}"
            temporary = path.with_suffix(f".tmp.{suffix}")
            fig.savefig(temporary, dpi=300)
            temporary.replace(path)
        plt.close(fig)


if __name__ == "__main__":
    main()
