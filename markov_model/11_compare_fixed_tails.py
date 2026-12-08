"""Sammenlign nodeinndelingene og beregn forsøksresultater separat."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "outputs/markov"
TRIAL = ORIGINAL / "fixed_tails_trial"
DIRECTIONS = ("up", "down")


def read_weeks(folder, name):
    return pd.read_csv(folder / f"{name}.csv", index_col="week")


def compare_nodes(weekly, baseline, betas, folder, method):
    prices = read_weeks(folder, "emps_price_nodes")
    counts = read_weeks(folder, "emps_node_counts")
    assignments = read_weeks(folder, "emps_scenario_assignments")
    if not all(weekly.index.equals(frame.index) for frame in (prices, counts, assignments)):
        raise ValueError("Ukeindeksene stemmer ikke overens.")
    if not weekly.columns.equals(assignments.columns):
        raise ValueError("Scenariokolonnene står i ulik rekkefølge.")
    shares = counts.div(counts.sum(axis=1), axis=0)
    mean = (prices * shares).sum(axis=1)
    np.testing.assert_allclose(mean, weekly.mean(axis=1))
    deviations = prices.sub(mean, axis=0)
    std = (deviations.pow(2) * shares).sum(axis=1).pow(0.5)
    raw_std = weekly.std(axis=1, ddof=0)
    metrics = pd.DataFrame({
        "method": method, "emps_std": raw_std, "node_std": std,
        "std_ratio": std.div(raw_std.where(raw_std > 0)),
        "emps_min": weekly.min(axis=1), "node_1": prices.iloc[:, 0],
        "emps_max": weekly.max(axis=1), "node_7": prices.iloc[:, -1],
    })
    rows = []
    for week in weekly.index:
        for i, node in enumerate(prices.columns, start=1):
            row = {"week": week, "node": i, "n_scenarios": counts.at[week, node],
                   "energy_price": prices.at[week, node], "mean_energy_price": mean.at[week],
                   "energy_deviation": deviations.at[week, node]}
            for direction in DIRECTIONS:
                prefix = f"mfrr_{direction}"
                reference = baseline.at[week, f"{prefix}_baseline"]
                delta = betas[direction] * deviations.at[week, node]
                row[f"{prefix}_baseline"] = reference
                row[f"{prefix}_correction"] = delta
                row[f"{prefix}_corrected"] = reference + delta
                row[f"{prefix}_baseline_interpolated"] = baseline.at[week, f"{prefix}_interpolated"]
            rows.append(row)
    result = pd.DataFrame(rows)
    for direction in DIRECTIONS:
        prefix = f"mfrr_{direction}"
        delta = deviations * betas[direction]
        metrics[f"{prefix}_mean_abs_correction"] = (delta.abs() * shares).sum(axis=1)
        metrics[f"{prefix}_max_abs_correction"] = delta.abs().max(axis=1)
        np.testing.assert_allclose((delta * shares).sum(axis=1), 0, atol=1e-10)
    return metrics, result


def main():
    weekly = read_weeks(ROOT / "Data/processed/emps", "emps_weekly_prices")
    baseline = read_weeks(ORIGINAL, "mfrr_deterministic_weekly_baseline")
    regression = pd.read_csv(ORIGINAL / "mfrr_regression_coefficients.csv")
    betas = regression.loc[regression["period"].astype(str).eq("2025")].set_index("direction")["beta"]
    original, original_prices = compare_nodes(weekly, baseline, betas, ORIGINAL, "original")
    reference = pd.read_csv(ORIGINAL / "mfrr_node_dependent_prices_2025.csv")
    pd.testing.assert_frame_equal(original_prices, reference, check_dtype=False)
    trial, trial_prices = compare_nodes(weekly, baseline, betas, TRIAL, "fixed_tails")

    # Bruk samme overgangsberegning som steg 03, med egne forsøksstier.
    spec = spec_from_file_location("trial_transitions", Path(__file__).with_name("03_transitions.py"))
    transitions = module_from_spec(spec)
    spec.loader.exec_module(transitions)
    transitions.OUTPUT = TRIAL
    transitions.ASSIGNMENTS = TRIAL / "emps_scenario_assignments.csv"
    transitions.NODE_PRICES = TRIAL / "emps_price_nodes.csv"
    transitions.main()

    metrics = pd.concat([original, trial])
    metrics.to_csv(TRIAL / "node_method_comparison_weekly.csv")
    trial_prices.to_csv(TRIAL / "mfrr_node_dependent_prices_2025.csv", index=False)
    summary = []
    for method, group in metrics.groupby("method", sort=False):
        row = {"method": method, "mean_std_ratio": group["std_ratio"].mean()}
        for direction in DIRECTIONS:
            prefix = f"mfrr_{direction}"
            row[f"{prefix}_median_weekly_mean_abs"] = group[f"{prefix}_mean_abs_correction"].median()
            row[f"{prefix}_max_abs"] = group[f"{prefix}_max_abs_correction"].max()
        summary.append(row)
    summary = pd.DataFrame(summary)
    summary.to_csv(TRIAL / "node_method_comparison_summary.csv", index=False)
    print(summary.round(4).to_string(index=False))
    largest = weekly.std(axis=1, ddof=0).nlargest(3).index
    print(metrics.loc[largest, ["method", "emps_min", "node_1", "node_7",
                               "emps_max", "std_ratio"]].round(3).to_string())


if __name__ == "__main__":
    main()
