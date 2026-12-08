"""Test prisnoder med faste yttergrupper og lagre resultatene separat."""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "Data/processed/emps/emps_weekly_prices.csv"
OUTPUT = ROOT / "outputs/markov/fixed_tails_trial"
MIN_SCENARIOS = 5


def assign_week(prices):
    """Finn nodetilhørighet, gjennomsnittspris og scenarioantall for én uke."""
    prices = np.asarray(prices, dtype=float)
    if prices.shape != (58,) or not np.isfinite(prices).all():
        raise ValueError("Expected 58 finite scenario prices.")

    # Behold de opprinnelige scenarioindeksene, slik at samme værår
    # kan følges fra uke til uke etter at prisene er sortert.
    order = np.argsort(prices, kind="stable")
    sorted_prices = prices[order]
    minimum = MIN_SCENARIOS
    # Start med de fem laveste og de fem høyeste prisene.
    # Utvid yttergruppene hvis flere scenarioer har samme pris ved skillet.
    left = np.searchsorted(sorted_prices, sorted_prices[minimum - 1], side="right")
    right = np.searchsorted(sorted_prices, sorted_prices[-minimum], side="left")
    if right - left < 5 * minimum:
        raise ValueError("Too few scenarios remain for five middle groups.")

    low = sorted_prices[:left].mean()
    high = sorted_prices[right:].mean()
    # Del intervallet mellom yttergruppenes gjennomsnittspriser i fem.
    # De fire indre delingspunktene blir målgrenser for midtgruppene.
    targets = np.linspace(low, high, 6)[1:-1]
    # Et skille ved k legger de første k sorterte prisene til venstre.
    # Legg bare skillet mellom ulike priser, slik at like priser holdes sammen.
    cuts = [k for k in range(left + 1, right)
            if sorted_prices[k - 1] < sorted_prices[k]]

    def can_finish(start, groups_remaining):
        # Sjekk om resten kan deles i grupper med minst fem scenarioer.
        # Det tidligste gyldige skillet gir mest plass til gruppene etterpå.
        for _ in range(groups_remaining - 1):
            next_cut = next((k for k in cuts if k - start >= minimum), None)
            if next_cut is None:
                return False
            start = next_cut
        return right - start >= minimum

    boundaries = [0, left]
    for i, target in enumerate(targets):
        start = boundaries[-1]
        # Sjekk både gruppen som avsluttes nå og gruppene som gjenstår.
        feasible = [k for k in cuts
                    if k - start >= minimum and can_finish(k, 4 - i)]
        if not feasible:
            raise ValueError("Cannot form seven groups without splitting equal prices.")
        # Velg skillet med midtpunkt nærmest målgrensen.
        # Ved likt avvik velges det laveste skillet.
        chosen = min(feasible, key=lambda k: (
            abs((sorted_prices[k - 1] + sorted_prices[k]) / 2 - target), k
        ))
        boundaries.append(chosen)
    boundaries.extend([right, len(prices)])

    assignments = np.empty(len(prices), dtype=int)
    node_prices = np.empty(7)
    for i, (start, end) in enumerate(zip(boundaries[:-1], boundaries[1:])):
        # Sett nodenumrene tilbake i den opprinnelige scenariorekkefølgen.
        assignments[order[start:end]] = i + 1
        node_prices[i] = sorted_prices[start:end].mean()
    return assignments, node_prices, np.diff(boundaries)


def main():
    weekly = pd.read_csv(INPUT, index_col="week")
    if weekly.shape != (52, 58) or weekly.index.tolist() != list(range(1, 53)):
        raise ValueError("Expected weeks 1–52 with 58 scenario columns.")

    assignments, nodes, counts = [], [], []
    for week, row in weekly.iterrows():
        try:
            allocation, prices, occupancy = assign_week(row.to_numpy())
        except ValueError as exc:
            raise ValueError(f"Week {week}: {exc}") from exc
        assignments.append(allocation)
        nodes.append(prices)
        counts.append(occupancy)

    columns = [f"node_{i}" for i in range(1, 8)]
    node_prices = pd.DataFrame(nodes, index=weekly.index, columns=columns)
    node_counts = pd.DataFrame(counts, index=weekly.index, columns=columns)
    scenario_nodes = pd.DataFrame(assignments, index=weekly.index, columns=weekly.columns)
    # Kontroller at ingen scenarioer er mistet, og at hver node har nok data.
    np.testing.assert_array_equal(node_counts.sum(axis=1), np.full(52, 58))
    if node_counts.to_numpy().min() < MIN_SCENARIOS:
        raise ValueError("At least one node contains fewer than five scenarios.")
    # Nodeprisene skal bevare ukesmiddelet når de vektes med scenarioantallet.
    np.testing.assert_allclose((node_prices * node_counts).sum(axis=1) / 58, weekly.mean(axis=1))

    OUTPUT.mkdir(parents=True, exist_ok=True)
    node_prices.to_csv(OUTPUT / "emps_price_nodes.csv")
    node_counts.to_csv(OUTPUT / "emps_node_counts.csv")
    scenario_nodes.to_csv(OUTPUT / "emps_scenario_assignments.csv")
    print("Week 10 node counts:", node_counts.loc[10].tolist())
    print("Week 10 node prices:", node_prices.loc[10].round(2).tolist())
    print("All 52 weeks passed. Results saved to:", OUTPUT)


if __name__ == "__main__":
    main()
