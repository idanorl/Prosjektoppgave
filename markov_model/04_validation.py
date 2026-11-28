"""Kontroller den første Markov-modellen mot de opprinnelige EMPS-scenarioene.

Kjør fra prosjektroten: python markov_model/04_validation.py

Dette er en kontroll mot treningsdataene (in-sample), ikke en uavhengig
prognosetest. Ingen overgangssannsynligheter endres i denne filen.
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Finn prosjektroten, og bruk resultatene fra de tre første skriptene.
ROOT = Path(__file__).resolve().parents[1]
WEEKLY_FILE = ROOT / "Data/processed/emps/emps_weekly_prices.csv"
OUT = ROOT / "outputs/markov"
N_NODES = 7


def main():
    # Rad = uke. Kolonne = scenario. Alle tre tabellene skal ha samme uker.
    weekly = pd.read_csv(WEEKLY_FILE, index_col="week")
    assignments = pd.read_csv(OUT / "emps_scenario_assignments.csv", index_col="week")
    nodes = pd.read_csv(OUT / "emps_price_nodes.csv", index_col="week")
    transitions = pd.read_csv(OUT / "emps_transitions.csv")

    if weekly.shape != (52, 58) or assignments.shape != weekly.shape or nodes.shape != (52, N_NODES):
        raise ValueError("Forventet 52 uker, 58 scenarioer og 7 prisnoder.")
    if not (weekly.index.equals(assignments.index) and weekly.index.equals(nodes.index)):
        raise ValueError("Ukenumrene stemmer ikke overens.")
    if not weekly.columns.equals(assignments.columns):
        raise ValueError("Scenario-kolonnene er ikke i samme rekkefølge.")
    if not np.isfinite(weekly.to_numpy()).all():
        raise ValueError("Ugyldige EMPS-priser.")
    if transitions.shape[0] != 51 * N_NODES * N_NODES:
        raise ValueError("Forventet 51 overgangsmatriser på 7 x 7.")

    # DEL 1: Kontroller gjennomsnitt og spredning i hver uke.
    weekly_checks = []
    for week in weekly.index:
        prices = weekly.loc[week].to_numpy(dtype=float)
        node_id = assignments.loc[week].to_numpy(dtype=int)
        node_prices = nodes.loc[week].to_numpy(dtype=float)
        if not np.isin(node_id, np.arange(1, N_NODES + 1)).all():
            raise ValueError(f"Ugyldige nodenumre i uke {week}.")

        # Andel scenarioer i hver node (nodevekter).
        counts = np.bincount(node_id - 1, minlength=N_NODES)
        weights = counts / len(prices)

        # Markov-tilnærmingen erstatter alle priser i samme node med nodeprisen.
        represented_prices = node_prices[node_id - 1]
        emps_mean = prices.mean()
        markov_mean = weights @ node_prices
        emps_std = prices.std(ddof=0)
        markov_std = represented_prices.std(ddof=0)
        weekly_checks.append({
            "week": week,
            "emps_mean": emps_mean,
            "markov_mean": markov_mean,
            "mean_error": markov_mean - emps_mean,
            "emps_std": emps_std,
            "markov_std": markov_std,
            "std_ratio": markov_std / emps_std if emps_std > 0 else np.nan,
            "node_approx_rmse": np.sqrt(np.mean((represented_prices - prices) ** 2)),
        })
    weekly_checks = pd.DataFrame(weekly_checks)

    # DEL 2: Kontroller forventet pris i neste uke, gitt dagens node.
    conditional_checks = []
    for week in range(1, 52):
        current_node_id = assignments.loc[week].to_numpy(dtype=int)
        next_emps_prices = weekly.loc[week + 1].to_numpy(dtype=float)
        next_node_prices = nodes.loc[week + 1].to_numpy(dtype=float)

        # Hent overgangsmatrisen for akkurat dette ukeparret.
        subset = transitions.loc[transitions.week_from == week]
        matrix = subset.pivot(index="node_from", columns="node_to", values="probability")
        matrix = matrix.reindex(index=range(1, 8), columns=range(1, 8))
        if matrix.isna().any().any() or not np.allclose(matrix.sum(axis=1), 1):
            raise ValueError(f"Ugyldig overgangsmatrise for uke {week}.")

        for node in range(1, N_NODES + 1):
            # Velg scenarioene som ligger i denne noden i uke t.
            mask = current_node_id == node
            n = int(mask.sum())
            if n == 0:
                raise ValueError(f"Tom node {node} i uke {week}.")

            # Original: gjennomsnittlig EMPS-pris neste uke for disse scenarioene.
            emps_expected = next_emps_prices[mask].mean()

            # Markov: overgangssannsynligheter ganger neste ukes nodepriser.
            markov_expected = matrix.loc[node].to_numpy() @ next_node_prices
            conditional_checks.append({
                "week_from": week,
                "week_to": week + 1,
                "node_from": node,
                "n_scenarios": n,
                "emps_conditional_mean": emps_expected,
                "markov_conditional_mean": markov_expected,
                "error": markov_expected - emps_expected,
                "abs_error": abs(markov_expected - emps_expected),
            })
    conditional_checks = pd.DataFrame(conditional_checks)

    # Lagre tallene slik at de kan brukes i rapporten.
    OUT.mkdir(parents=True, exist_ok=True)
    weekly_checks.to_csv(OUT / "emps_validation_weekly.csv", index=False)
    conditional_checks.to_csv(OUT / "emps_validation_conditional.csv", index=False)

    # FIGUR 1: Sammenlign forventet ukespris fra EMPS og Markov.
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(weekly_checks.week, weekly_checks.emps_mean, label="EMPS")
    ax.plot(weekly_checks.week, weekly_checks.markov_mean, "--", label="Markov")
    ax.set(xlabel="Uke", ylabel="Gjennomsnittspris (EUR/MWh)",
           title="Forventet ukespris: EMPS og Markov")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "validation_mean_prices.png", dpi=180)
    plt.close(fig)

    # FIGUR 2: Spredning i de opprinnelige og representerte prisene.
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(weekly_checks.week, weekly_checks.emps_std, label="EMPS")
    ax.plot(weekly_checks.week, weekly_checks.markov_std, "--", label="Markov")
    ax.set(xlabel="Uke", ylabel="Standardavvik (EUR/MWh)",
           title="Prisvariasjon per uke")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "validation_price_variability.png", dpi=180)
    plt.close(fig)

    # FIGUR 3: Hvor mye avviker betinget forventet pris for hver node og uke?
    errors = conditional_checks.pivot(index="node_from", columns="week_from", values="error")
    fig, ax = plt.subplots(figsize=(11, 3.8))
    bound = max(float(np.abs(errors.to_numpy()).max()), 1e-9)
    im = ax.imshow(errors.to_numpy(), aspect="auto", origin="lower",
                   cmap="coolwarm", vmin=-bound, vmax=bound,
                   extent=(0.5, 51.5, 0.5, 7.5))
    ax.set(xlabel="Uke t", ylabel="Node i uke t",
           title="Avvik i betinget forventet pris: Markov minus EMPS")
    fig.colorbar(im, ax=ax, label="Avvik (EUR/MWh)")
    fig.tight_layout()
    fig.savefig(OUT / "validation_conditional_errors.png", dpi=180)
    plt.close(fig)

    # Oppsummer de viktigste kontrollene i terminalen.
    print("\nVALIDERING AV MARKOV-MODELLEN")
    print(f"Største avvik i ukentlig gjennomsnitt: {weekly_checks.mean_error.abs().max():.8f} EUR/MWh")
    print(f"Gjennomsnittlig forhold mellom standardavvik (Markov/EMPS): {weekly_checks.std_ratio.mean():.3f}")
    print(f"Gjennomsnittlig absolutt avvik i betinget forventning: {conditional_checks.abs_error.mean():.3f} EUR/MWh")
    print(f"Største absolutt avvik i betinget forventning: {conditional_checks.abs_error.max():.3f} EUR/MWh")
    print("\nDe fem største betingede avvikene:")
    print(conditional_checks.nlargest(5, "abs_error")[
        ["week_from", "node_from", "n_scenarios", "emps_conditional_mean",
         "markov_conditional_mean", "error"]
    ].round(2).to_string(index=False))
    print(f"\nCSV-tabeller og tre figurer er lagret i: {OUT}")
    print("Merk: Dette er en in-sample kontroll, ikke en uavhengig validering.")


if __name__ == "__main__":
    main()
