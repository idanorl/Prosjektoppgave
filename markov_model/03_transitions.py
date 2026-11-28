"""Beregn ukentlige overgangssannsynligheter mellom 7 energiprisnoder.

Følger hvert av de 58 EMPS-værårene fra uke t til uke t+1.
Dette er første estimat fra Mo et al. (2001), ligning (1),
uten den etterfølgende optimeringen av sannsynlighetene.
"""
from pathlib import Path
import numpy as np
import pandas as pd

# Bruk samme prosjektrot og resultatmappe som i 02_price_nodes.py.
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "outputs/markov"
ASSIGNMENTS = OUTPUT / "emps_scenario_assignments.csv"
NODE_PRICES = OUTPUT / "emps_price_nodes.csv"
N_NODES = 7


def main():
    # Hver rad er en uke, hver kolonne er ett værår.
    # Tallet i cellen forteller hvilken prisnode væråret ligger i (1–7).
    assignments = pd.read_csv(ASSIGNMENTS, index_col="week")
    node_prices = pd.read_csv(NODE_PRICES, index_col="week")

    # Kontroller at de to filene beskriver de samme 52 ukene.
    if assignments.shape[0] != 52 or assignments.shape[1] != 58:
        raise ValueError("Forventet 52 uker og 58 scenarioer.")
    if not assignments.index.equals(node_prices.index):
        raise ValueError("Ukenumrene i filene stemmer ikke overens.")
    if not np.isin(assignments.to_numpy(), np.arange(1, N_NODES + 1)).all():
        raise ValueError("Nodetilhørighet må være heltall fra 1 til 7.")

    transitions = []  # Én rad for hver overgang fra node i til node j.
    checks = []       # Enkel kontroll av hvor godt modellen beskriver prisene.

    # Vi har 51 overganger: uke 1→2, 2→3, ..., 51→52.
    # Vi antar IKKE at uke 52 automatisk går til uke 1.
    for week in range(1, 52):
        # Samme plass i de to arrayene betyr samme simulerte værår.
        current = assignments.loc[week].to_numpy(dtype=int)
        following = assignments.loc[week + 1].to_numpy(dtype=int)

        # Matrise med antall observerte overganger, 7 × 7.
        counts = np.zeros((N_NODES, N_NODES), dtype=int)
        for start_node, end_node in zip(current, following):
            counts[start_node - 1, end_node - 1] += 1

        # Antall scenarioer som starter i hver node.
        row_totals = counts.sum(axis=1)
        if (row_totals == 0).any():
            raise ValueError(f"Uke {week}: minst én startnode er tom.")

        # Del hver rad på antall scenarioer i startnoden.
        # Da blir hver rad en sannsynlighetsfordeling som summerer til 1.
        probabilities = counts / row_totals[:, None]
        assert np.allclose(probabilities.sum(axis=1), 1.0)
        assert counts.sum() == 58

        # Lagre både antall overganger og sannsynlighetene.
        for i in range(N_NODES):
            for j in range(N_NODES):
                transitions.append({
                    "week_from": week,
                    "week_to": week + 1,
                    "node_from": i + 1,
                    "node_to": j + 1,
                    "transition_count": int(counts[i, j]),
                    "start_node_count": int(row_totals[i]),
                    "probability": float(probabilities[i, j]),
                })

        # Kontroll: med de observerte nodeandelene skal overgangene
        # gi nøyaktig de observerte nodeandelene i neste uke.
        shares_now = row_totals / 58
        predicted_shares_next = shares_now @ probabilities
        actual_shares_next = np.bincount(following - 1, minlength=N_NODES) / 58
        assert np.allclose(predicted_shares_next, actual_shares_next)

        # En enkel pris-kontroll. Nodepriser er gjennomsnitt av scenarioene,
        # derfor blir gjennomsnittet i neste uke bevart med riktige nodevekter.
        next_node_prices = node_prices.loc[week + 1].to_numpy(dtype=float)
        expected_next_price = predicted_shares_next @ next_node_prices
        checks.append({"week": week, "next_week": week + 1,
                       "expected_next_price_eur_mwh": expected_next_price})

    OUTPUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(transitions).to_csv(OUTPUT / "emps_transitions.csv", index=False)
    pd.DataFrame(checks).to_csv(OUTPUT / "emps_transition_checks.csv", index=False)

    # Vis én overgangsmatrise i terminalen, med sannsynligheter i prosent.
    example = pd.DataFrame(transitions)
    matrix = example.loc[example.week_from == 1].pivot(
        index="node_from", columns="node_to", values="probability"
    )
    print("Overgangsmatrise fra uke 1 til uke 2 (%):")
    print((100 * matrix).round(1).to_string())
    print("\nKontroller bestått. Lagret:")
    print(OUTPUT / "emps_transitions.csv")
    print(OUTPUT / "emps_transition_checks.csv")


if __name__ == "__main__":
    main()
