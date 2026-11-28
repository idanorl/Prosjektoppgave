"""Lag 7 representative energiprisnoder for hver uke fra EMPS-data.



"""

from pathlib import Path
import numpy as np
import pandas as pd

# Finn prosjektmappen: ett nivå opp fra mappen der dette skriptet ligger.
ROOT = Path(__file__).resolve().parents[1]
# Filen fra steg 1: 52 uker (rader) og 58 værår (kolonner).
INPUT = ROOT / 'Data/processed/emps/emps_weekly_prices.csv'
# Her lagres resultatene fra Markov-analysen.
OUTPUT = ROOT / 'outputs/markov'
# Vi ønsker 7 prisnivåer hver uke, med minst 5 værår i hver gruppe.
N_NODES = 7
MIN_SCENARIOS = 5


def assign_week(values: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Del prisene fra én uke inn i 7 grupper (prisnoder).

    Returnerer:
      assignment: nodenummer (1–7) for hvert av de 58 værårene
      node_prices: gjennomsnittspris for hver av de 7 nodene
      counts: antall værår i hver node

    Vi prøver å dele PRISINTERVALLET jevnt, men sørger for minst
    5 scenarioer i hver node. Like priser holdes i samme node.
    """
    # Gjør ukens 58 priser om til en talltabell (NumPy-array).
    values = np.asarray(values, dtype=float)
    n = len(values)  # Hvor mange scenarioer har vi denne uken?
    # Stopp hvis vi har for få scenarioer eller ugyldige prisverdier.
    if n < N_NODES * MIN_SCENARIOS or not np.isfinite(values).all():
        raise ValueError('Insufficient scenarios or non-finite prices')
    # Finn rekkefølgen fra laveste til høyeste pris.
    order = np.argsort(values, kind='stable')
    sorted_prices = values[order]  # Prisene sortert i stigende rekkefølge.
    if np.unique(sorted_prices).size < N_NODES:
        raise ValueError('Fewer distinct prices than requested nodes')

    # Finn gjennomsnittet av de 5 laveste og 5 høyeste prisene.
    low = sorted_prices[:MIN_SCENARIOS].mean()
    high = sorted_prices[-MIN_SCENARIOS:].mean()
    # Lag 7 jevnt fordelte referansepriser mellom lavt og høyt prisnivå.
    # Midtpunktene mellom dem blir ønskede grenser mellom nodene.
    levels = np.linspace(low, high, N_NODES)
    targets = (levels[:-1] + levels[1:]) / 2

    # Finn steder der vi KAN sette en grense mellom to grupper.
    # Vi deler aldri to helt like priser mellom ulike noder.
    cuts = [k for k in range(MIN_SCENARIOS, n - MIN_SCENARIOS + 1)
            if sorted_prices[k - 1] < sorted_prices[k]]
    # Finn de 6 beste grensene mellom de 7 nodene.
    # Vi bruker dynamisk programmering: prøver mulige grenser og
    # beholder den beste løsningen underveis.
    # "Best" betyr grenser nær de ønskede prisnivåene, samtidig
    # som hver node får minst 5 scenarioer.
    states = {0: (0.0, [])}  # Start: ingen grenser valgt, ingen avvik.
    for boundary_index, target in enumerate(targets):
        new_states = {}
        remaining_groups = N_NODES - boundary_index - 1  # Grupper vi fortsatt må lage.
        for k in cuts:
            # Hopp over grensen hvis for få priser blir igjen til resten.
            if n - k < remaining_groups * MIN_SCENARIOS:
                continue
            possible = []
            for prev_k, (prev_cost, path) in states.items():
                # Hver gruppe må inneholde minst 5 scenarioer.
                if k - prev_k < MIN_SCENARIOS:
                    continue
                # Den faktiske prisgrensen ligger midt mellom to nabopriser.
                boundary_price = (sorted_prices[k - 1] + sorted_prices[k]) / 2
                # Gi en straff når grensen ligger langt fra ønsket prisgrense.
                possible.append((prev_cost + (boundary_price - target) ** 2, path + [k]))
            if possible:
                # Behold løsningen med minst samlet avvik for denne grensen.
                new_states[k] = min(possible, key=lambda item: item[0])
        if not new_states:
            raise ValueError('Cannot form seven distinct nodes with minimum occupancy')
        states = new_states

    # Velg til slutt den kombinasjonen av 6 grenser som gir minst avvik.
    _, cut_positions = min(states.values(), key=lambda item: item[0])
    bounds = [0] + cut_positions + [n]  # Start og slutt på hver gruppe.
    sorted_assignment = np.empty(n, dtype=int)
    node_prices = np.empty(N_NODES)
    counts = np.empty(N_NODES, dtype=int)
    # Regn ut gjennomsnittspris og antall scenarioer for hver node.
    for node, (a, b) in enumerate(zip(bounds[:-1], bounds[1:]), start=1):
        sorted_assignment[a:b] = node
        node_prices[node - 1] = sorted_prices[a:b].mean()
        counts[node - 1] = b - a
    # Sett nodenumrene tilbake i den opprinnelige scenariorekkefølgen.
    # Dette er viktig når vi senere skal følge samme værår fra uke til uke.
    assignment = np.empty(n, dtype=int)
    assignment[order] = sorted_assignment
    return assignment, node_prices, counts


def main():
    # Les inn ukesprisene som ble laget av 01_prepare_emps.py.
    weekly = pd.read_csv(INPUT, index_col='week')
    # Kontroller at datasettet har forventet størrelse og riktige ukenumre.
    if weekly.shape != (52, 58):
        raise ValueError(f'Expected 52 weeks × 58 scenarios, got {weekly.shape}')
    if weekly.index.tolist() != list(range(1, 53)):
        raise ValueError('Week index must be 1 through 52')
    if weekly.columns.duplicated().any():
        raise ValueError('Duplicate scenario columns')

    # Her samler vi resultatene fra alle ukene.
    nodes, assignments, counts = [], [], []
    # Gå gjennom én uke om gangen.
    for week, row in weekly.iterrows():
        scenario_nodes, node_prices, node_counts = assign_week(row.to_numpy(dtype=float))
        nodes.append(node_prices)
        assignments.append(scenario_nodes)
        counts.append(node_counts)
    # Lag tre tabeller: nodepriser, nodetilhørighet og antall per node.
    columns = [f'node_{i}' for i in range(1, N_NODES + 1)]
    node_df = pd.DataFrame(nodes, index=weekly.index, columns=columns)
    assignment_df = pd.DataFrame(assignments, index=weekly.index, columns=weekly.columns)
    count_df = pd.DataFrame(counts, index=weekly.index, columns=columns)
    # Sjekk at alle noder har minst 5 scenarioer, og at ingen er mistet.
    assert (count_df.to_numpy() >= MIN_SCENARIOS).all()
    assert (count_df.sum(axis=1) == 58).all()
    # Vektet snitt av nodeprisene skal være lik snittet av de 58 prisene.
    assert np.allclose((node_df * count_df).sum(axis=1) / 58, weekly.mean(axis=1))

    # Lag resultatmappen hvis den ikke finnes, og skriv tre CSV-filer.
    OUTPUT.mkdir(parents=True, exist_ok=True)
    node_df.to_csv(OUTPUT / 'emps_price_nodes.csv', index_label='week')
    assignment_df.to_csv(OUTPUT / 'emps_scenario_assignments.csv', index_label='week')
    count_df.to_csv(OUTPUT / 'emps_node_counts.csv', index_label='week')
    print('Node prices, first 5 weeks (EUR/MWh):')
    print(node_df.head().round(2).to_string())
    print('\nNode occupancy, first 5 weeks:')
    print(count_df.head().to_string())
    print('\nAll checks passed. Saved files to:', OUTPUT)


# Kjør main() bare når vi starter denne filen direkte.
if __name__ == '__main__':
    main()
