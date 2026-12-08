"""Print the report's three Markov transition tables from saved model outputs."""

from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
MARKOV = ROOT / "outputs/markov"
FIXED_TAILS = MARKOV / "fixed_tails_trial"
GROUPS = ["Low", "Medium", "High"]


def price_group(prices, lower, upper):
    return pd.cut(prices, [-float("inf"), lower, upper, float("inf")],
                  labels=GROUPS, right=False)


def print_table(title, counts):
    totals = counts.sum(axis=1)
    percentages = counts.div(totals, axis=0).mul(100)
    print(f"\n{title}")
    print(percentages.assign(Scenarios=totals).to_csv(float_format="%.1f"), end="")


def main():
    threshold_file = ROOT / "outputs/analysis_2024_2026/no2_reserve_price_state_thresholds_2024_2026.csv"
    thresholds = pd.read_csv(threshold_file).set_index(["product", "direction"])
    limits = thresholds.loc[("mFRR", "Up"), ["q33_333", "q66_667"]]
    baseline = pd.read_csv(MARKOV / "mfrr_deterministic_weekly_baseline.csv").sort_values("week")
    nodes = pd.read_csv(FIXED_TAILS / "mfrr_node_dependent_prices_2025.csv")
    transitions = pd.read_csv(FIXED_TAILS / "emps_transitions.csv")
    if baseline.week.tolist() != list(range(1, 53)):
        raise ValueError("Expected one reference price for each of the 52 model weeks.")

    week_ten = transitions.loc[transitions.week_from.eq(10) & transitions.week_to.eq(11)]
    node_counts = week_ten.pivot(index="node_from", columns="node_to", values="transition_count")
    if node_counts.shape != (7, 7) or node_counts.sum().sum() != 58:
        raise ValueError("Expected a 7-by-7 matrix covering 58 scenarios for weeks 10 and 11.")
    print_table("Electricity price nodes, model weeks 10 to 11", node_counts)

    reference = price_group(baseline.mfrr_up_baseline, *limits)
    fixed = pd.crosstab(reference.iloc[:-1].array, reference.iloc[1:].array)
    print_table("Upward mFRR, fixed weekly reference", fixed)

    node_groups = price_group(nodes.set_index(["week", "node"]).mfrr_up_corrected, *limits)
    origin = node_groups.reindex(pd.MultiIndex.from_frame(transitions[["week_from", "node_from"]]))
    destination = node_groups.reindex(pd.MultiIndex.from_frame(transitions[["week_to", "node_to"]]))
    if origin.isna().any() or destination.isna().any():
        raise ValueError("Every transition must match a corrected price at both ends.")
    corrected = pd.crosstab(origin.array, destination.array,
                            values=transitions.transition_count, aggfunc="sum")
    corrected = corrected.reindex(index=GROUPS, columns=GROUPS).fillna(0).astype(int)
    if corrected.sum().sum() != 58 * 51:
        raise ValueError("Expected 58 scenarios for each of the 51 consecutive week pairs.")
    print_table("Upward mFRR, corrected prices", corrected)


if __name__ == "__main__":
    main()
