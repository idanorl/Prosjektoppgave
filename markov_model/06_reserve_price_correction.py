"""Steg 6: Korriger mFRR-kapasitetspriser for hver energiprisnode.

Kjør fra prosjektroten:
    python markov_model/06_reserve_price_correction.py

Bruker resultatene fra steg 2 (prisnoder) og steg 5 (regresjon og referansepris).
Ingen originalfiler endres. Vi klipper IKKE negative priser automatisk.
"""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# 1) Hvor ligger filene?
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "markov"
NODES_FILE = OUT / "emps_price_nodes.csv"
COUNTS_FILE = OUT / "emps_node_counts.csv"
BASELINE_FILE = OUT / "mfrr_deterministic_weekly_baseline.csv"
REGRESSION_FILE = OUT / "mfrr_regression_coefficients.csv"

# 2) Les resultatene fra tidligere steg.
for path in (NODES_FILE, COUNTS_FILE, BASELINE_FILE, REGRESSION_FILE):
    if not path.is_file():
        raise FileNotFoundError(f"Finner ikke {path}. Kjør steg 02 og 05 først.")

nodes = pd.read_csv(NODES_FILE).set_index("week")
counts = pd.read_csv(COUNTS_FILE).set_index("week")
baseline = pd.read_csv(BASELINE_FILE).set_index("week")
regression = pd.read_csv(REGRESSION_FILE)

# 3) Sjekk at alle 52 ukene og alle 7 nodene er med.
node_cols = [f"node_{i}" for i in range(1, 8)]
weeks = list(range(1, 53))
if (nodes.index.tolist() != weeks or counts.index.tolist() != weeks
        or baseline.index.tolist() != weeks):
    raise ValueError("Filene må ha uke 1–52 i samme rekkefølge.")
if not set(node_cols).issubset(nodes.columns) or not set(node_cols).issubset(counts.columns):
    raise ValueError("Mangler en eller flere av kolonnene node_1 ... node_7.")

energy = nodes[node_cols].astype(float)
occupancy = counts[node_cols].astype(float)
if not np.isfinite(energy.to_numpy()).all() or not np.isfinite(occupancy.to_numpy()).all():
    raise ValueError("Ugyldige nodepriser eller antall scenarioer.")
if (occupancy <= 0).any().any() or not np.allclose(occupancy.sum(axis=1), 58):
    raise ValueError("Antall scenarioer må være positivt, og summere til 58 hver uke.")

# 4) Finn forventet energipris for hver uke.
# Nodene har ulikt antall scenarioer, så vi bruker vektet gjennomsnitt.
mean_energy = (energy * occupancy).sum(axis=1) / occupancy.sum(axis=1)

# 5) Hent beta fra regresjonen for 2025 (ikke skriv inn avrundede tall).
betas = {}
for direction in ("up", "down"):
    match = regression.loc[
        (regression["period"].astype(str) == "2025")
        & (regression["direction"] == direction), "beta"
    ]
    if len(match) != 1 or not np.isfinite(float(match.iloc[0])):
        raise ValueError(f"Finner ikke nøyaktig én gyldig beta for 2025 / {direction}.")
    betas[direction] = float(match.iloc[0])

# 6) Korriger referanseprisen i hver node.
# En node over ukens gjennomsnitt får positiv/negativ korreksjon etter beta.
rows = []
for week in weeks:
    for i, node in enumerate(node_cols, start=1):
        e = float(energy.loc[week, node])
        e_mean = float(mean_energy.loc[week])
        row = {"week": week, "node": i, "n_scenarios": int(occupancy.loc[week, node]),
               "energy_price": e, "mean_energy_price": e_mean,
               "energy_deviation": e - e_mean}
        for direction in ("up", "down"):
            ref = float(baseline.loc[week, f"mfrr_{direction}_baseline"])
            if not np.isfinite(ref):
                raise ValueError(f"Mangler referansepris for {direction}, uke {week}.")
            correction = betas[direction] * (e - e_mean)
            row[f"mfrr_{direction}_baseline"] = ref
            row[f"mfrr_{direction}_correction"] = correction
            row[f"mfrr_{direction}_corrected"] = ref + correction
            row[f"mfrr_{direction}_baseline_interpolated"] = bool(
                baseline.loc[week, f"mfrr_{direction}_interpolated"]
            )
        rows.append(row)

result = pd.DataFrame(rows)

# 7) Kontroller at det vektede gjennomsnittet er lik referanseprisen.
# Dette gjelder UTEN klipping av negative verdier.
checks = []
for week, group in result.groupby("week", sort=True):
    weights = group["n_scenarios"].to_numpy(dtype=float)
    for direction in ("up", "down"):
        corrected_mean = np.average(group[f"mfrr_{direction}_corrected"], weights=weights)
        reference = float(group[f"mfrr_{direction}_baseline"].iloc[0])
        checks.append({"week": week, "direction": direction,
                       "baseline": reference, "weighted_corrected_mean": corrected_mean,
                       "difference": corrected_mean - reference})
checks_df = pd.DataFrame(checks)
if not np.allclose(checks_df["difference"], 0, atol=1e-9):
    raise AssertionError("Korrigerte priser bevarer ikke det vektede gjennomsnittet.")

# 8) Lagre resultater. Langt format er praktisk for videre analyse og plotting.
OUT.mkdir(parents=True, exist_ok=True)
result.to_csv(OUT / "mfrr_node_dependent_prices_2025.csv", index=False)
checks_df.to_csv(OUT / "mfrr_correction_checks.csv", index=False)

# 9) Figur: hvordan korrigerte priser varierer mellom nodene i en valgt uke.
# Endre tallet om du vil undersøke en annen uke.
PLOT_WEEK = 10
sample = result.loc[result["week"] == PLOT_WEEK]
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharex=True)
for ax, direction, label in zip(axes, ("up", "down"), ("mFRR CM Up", "mFRR CM Down")):
    ax.plot(sample["node"], sample[f"mfrr_{direction}_corrected"], "o-", label="Corrected price")
    ax.axhline(float(sample[f"mfrr_{direction}_baseline"].iloc[0]),
               linestyle="--", color="gray", label="Historical weekly reference (2025)")
    ax.set_title(label)
    ax.set_xlabel("Electricity price node (1 = lowest)")
    ax.set_ylabel("Reserve capacity price (EUR/MW/h)")
    ax.set_xticks(range(1, 8))
    ax.grid(alpha=0.2)
    ax.legend()
fig.suptitle(f"Reserve price correction in model week {PLOT_WEEK}")
fig.tight_layout()
for suffix in ("pdf", "png"):
    path = OUT / f"mfrr_node_correction_example.{suffix}"
    temporary = path.with_suffix(f".tmp.{suffix}")
    fig.savefig(temporary, dpi=180)
    temporary.replace(path)
plt.close(fig)

# 10) Oppsummer resultatene og varsle om negative korrigerte priser.
print("\nRESERVEPRISKORREKSJON (2025)")
print(f"Beta opp: {betas['up']:.4f} | beta ned: {betas['down']:.4f}")
print(f"Antall rader: {len(result)} (52 uker x 7 noder)")
print(f"Største avvik fra vektet referansepris: {checks_df['difference'].abs().max():.10f}")
for direction in ("up", "down"):
    col = f"mfrr_{direction}_corrected"
    negative = result.loc[result[col] < 0, ["week", "node", col]]
    print(f"mFRR {direction}: min={result[col].min():.2f}, maks={result[col].max():.2f}, "
          f"negative nodepriser={len(negative)}")
    if not negative.empty:
        print("  Første negative verdier:")
        print(negative.head(5).to_string(index=False))

print("\nEksempel – uke 10:")
print(sample[["node", "energy_price", "mfrr_up_corrected", "mfrr_down_corrected"]]
      .round(2).to_string(index=False))
print("\nLagret i:", OUT)
