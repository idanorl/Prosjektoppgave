"""Plot weekly mFRR price bands from the node prices calculated in step 06."""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / "outputs" / "markov"
    nodes = pd.read_csv(output / "mfrr_node_dependent_prices_2025.csv")
    groups = nodes.groupby("week", sort=True)
    if groups.size().to_dict() != dict.fromkeys(range(1, 53), 7):
        raise ValueError("Expected seven nodes for each of the 52 model weeks.")
    weights = nodes["n_scenarios"]
    if not (weights.gt(0) & weights.mod(1).eq(0)).all():
        raise ValueError("Scenario counts must be positive integers.")
    if not groups["n_scenarios"].sum().eq(58).all():
        raise ValueError("Expected 58 scenarios in each model week.")

    fig, axes = plt.subplots(
        2, 1, figsize=(9, 5.8), sharex=True, layout="constrained"
    )
    panels = [("up", "mFRR CM Up", "#0072B2"),
              ("down", "mFRR CM Down", "#D55E00")]

    for ax, (direction, title, color) in zip(axes, panels):
        price_col = f"mfrr_{direction}_corrected"
        reference_col = f"mfrr_{direction}_baseline"
        if not np.isfinite(nodes[[price_col, reference_col]].to_numpy()).all():
            raise ValueError(f"Missing or invalid prices for {title}.")
        if not groups[reference_col].nunique().eq(1).all():
            raise ValueError(f"Expected one reference price per week for {title}.")

        rows = []
        for week, group in groups:
            scenario_prices = np.repeat(
                group[price_col].to_numpy(),
                group["n_scenarios"].to_numpy(dtype=int),
            )
            p10, p90 = np.percentile(scenario_prices, [10, 90])
            rows.append((week, group[reference_col].iloc[0], p10, p90))

        week, reference, p10, p90 = np.asarray(rows).T
        ax.fill_between(
            week, p10, p90, color=color, alpha=0.5, linewidth=0,
            label="Modelled prices (P10–P90)",
        )
        ax.plot(week, p10, color=color, linewidth=0.9)
        ax.plot(week, p90, color=color, linewidth=0.9)
        ax.plot(week, reference, color="#222222", linewidth=1.1, linestyle="--",
                label="Historical weekly reference price")
        ax.set_title(title, loc="left")
        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(loc="best", frameon=False)
        print(f"{title}: median P10–P90 width = {np.median(p90 - p10):.2f} EUR/MW/h")

    axes[-1].set(xlabel="Model week", xlim=(1, 52),
                 xticks=[1, 10, 20, 30, 40, 52])
    fig.supylabel("Reserve capacity price (EUR/MW/h)")
    for suffix in ("pdf", "png"):
        path = output / f"mfrr_weekly_price_band.{suffix}"
        temporary = path.with_suffix(f".tmp.{suffix}")
        fig.savefig(temporary, dpi=220)
        temporary.replace(path)
    plt.close(fig)


if __name__ == "__main__":
    main()
