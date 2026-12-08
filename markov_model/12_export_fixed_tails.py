"""Eksporter figurer  for forsøket med faste yttergrupper."""
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parents[1] / "outputs/markov/fixed_tails_trial"
WEEK = 10
PANELS = [("up", "mFRR CM Up", "#0072B2"), ("down", "mFRR CM Down", "#D55E00")]
PRICE_LABEL = "Reserve capacity price (EUR/MW/h)"


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf")
    plt.close(fig)


def plot_week(nodes):
    sample = nodes.loc[nodes.week.eq(WEEK)].sort_values("node")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharex=True, layout="constrained")
    for ax, (direction, title, color) in zip(axes, PANELS):
        prefix = f"mfrr_{direction}"
        ax.plot(sample.node, sample[f"{prefix}_corrected"], "o-", color=color,
                label="Corrected price")
        ax.axhline(sample[f"{prefix}_baseline"].iloc[0], color="0.3", linestyle="--",
                   label="Historical weekly reference (2025)")
        ax.set(title=title, xlabel="Electricity price node (1 = lowest)", xticks=range(1, 8))
        ax.grid(axis="y", alpha=0.2)
        ax.legend(frameon=False, fontsize=9)
    fig.supylabel(PRICE_LABEL)
    fig.suptitle(f"Reserve price correction in model week {WEEK}")
    save(fig, "mfrr_node_correction_example")


def plot_band(nodes, *, full_range=False):
    fig, axes = plt.subplots(2, 1, figsize=(9, 5.8), sharex=True, layout="constrained")
    for ax, (direction, title, color) in zip(axes, PANELS):
        rows = []
        for week, group in nodes.groupby("week", sort=True):
            prices = group[f"mfrr_{direction}_corrected"].to_numpy()
            if full_range:
                lower, upper = prices.min(), prices.max()
            else:
                scenario_prices = np.repeat(prices, group.n_scenarios.to_numpy(dtype=int))
                lower, upper = np.percentile(scenario_prices, [10, 90])
            rows.append((week, group[f"mfrr_{direction}_baseline"].iloc[0], lower, upper))
        week, reference, lower, upper = np.asarray(rows).T
        interval = "min–max" if full_range else "P10–P90"
        ax.fill_between(week, lower, upper, color=color, alpha=0.5, linewidth=0,
                        label=f"Modelled node prices ({interval})")
        ax.plot(week, lower, color=color, linewidth=0.9)
        ax.plot(week, upper, color=color, linewidth=0.9)
        ax.plot(week, reference, "--", color="0.2", linewidth=1.1,
                label="Historical weekly reference price")
        ax.set_title(title, loc="left")
        ax.grid(axis="y", alpha=0.2)
        ax.legend(frameon=False)
        print(f"{title}: median {interval} width = {np.median(upper - lower):.3f} EUR/MW/h")
        if full_range:
            widest = np.argmax(upper - lower)
            print(f"  Widest range: {upper[widest] - lower[widest]:.3f} EUR/MW/h "
                  f"in model week {int(week[widest])}")
    axes[-1].set(xlabel="Model week", xlim=(1, 52), xticks=[1, 10, 20, 30, 40, 52])
    fig.supylabel(PRICE_LABEL)
    if full_range:
        fig.savefig(OUT / "mfrr_weekly_price_min_max.png", dpi=220)
    save(fig, "mfrr_weekly_price_min_max" if full_range else "mfrr_weekly_price_band")




def main():
    nodes = pd.read_csv(OUT / "mfrr_node_dependent_prices_2025.csv")
    groups = nodes.groupby("week")
    if groups.size().to_dict() != dict.fromkeys(range(1, 53), 7):
        raise ValueError("Expected seven nodes per model week.")
    if not groups.n_scenarios.sum().eq(58).all():
        raise ValueError("Expected 58 scenarios per model week.")
    plt.rcParams["pdf.fonttype"] = 42
    # export_table()
    plot_week(nodes)
    plot_band(nodes)
    plot_band(nodes, full_range=True)


if __name__ == "__main__":
    main()
