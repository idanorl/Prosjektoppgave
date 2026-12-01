"""Plot historical weekly price transitions for upward mFRR in NO2."""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


def main():
    root = Path(__file__).resolve().parents[1]
    folder = root / "outputs" / "analysis_2024_2026"
    data = pd.read_csv(folder / "no2_reserve_price_state_transitions_2024_2026.csv")
    states = ["Low", "Medium", "High"]
    rows = data.query("product == 'mFRR' and direction == 'Up'")
    counts = rows.pivot(index="from_state", columns="to_state", values="count")
    counts = counts.loc[states, states]
    totals = counts.sum(axis=1)
    percentages = counts.div(totals, axis=0) * 100

    fig, ax = plt.subplots(figsize=(6.5, 4.5), layout="constrained")
    heatmap = ax.imshow(percentages, cmap="Blues", vmin=0, vmax=100)
    for i in range(3):
        for j in range(3):
            value = percentages.iloc[i, j]
            ax.text(j, i, f"{value:.0f}%", ha="center", va="center",
                    color="white" if value >= 55 else "#172433",
                    fontsize=13, fontweight="bold" if i == j else "normal")
        ax.add_patch(plt.Rectangle((i - 0.5, i - 0.5), 1, 1,
                                   fill=False, edgecolor="#254564", linewidth=1))
    ax.set_xticks(range(3), states)
    ax.set_yticks(range(3), [f"{state} (n = {totals[state]})" for state in states])
    ax.set(xlabel="Price group next week", ylabel="Price group this week",
           title="Upward mFRR capacity price transitions in NO2")
    fig.colorbar(heatmap, ax=ax, label="Transition probability (%)", shrink=0.85)
    fig.savefig(folder / "figure_no2_mfrr_up_observed_transitions.png", dpi=300)
    plt.close(fig)


if __name__ == "__main__":
    main()
