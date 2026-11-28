"""Steg 5: Ukentlig mFRR-regresjon og deterministiske reservepriser.

Kjør fra prosjektroten:
    python markov_model/05_reserve_price_regression.py

Hovedvalg:
- ISO-uker i norsk tid (mandag til søndag), ISO-år 2025 som hovedår.
- Energi- og reservepris beregnes fra nøyaktig samme gyldige timer.
- Minst 95 % av ukens 168 timer må ha begge priser (>= 160 timer).
- Referansepriser for alle 52 modelluker hentes fra 2025.
- Manglende referanseuker fylles med lineær interpolasjon og merkes.

Originale datakilder endres aldri.
"""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# 1) Finn prosjektroten og filene som allerede finnes i prosjektet ditt.
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "markov"
OUT.mkdir(parents=True, exist_ok=True)

FILE_2024_2025 = (ROOT / "Data" / "processed" / "hourly_2024_2025"
                  / "combined_hourly_2024_2025.csv")

# 2026 ligger i en tidsstemplet undermappe hos deg.
# Bruk den konkrete mappen du viste i VS Code.
FILE_2026 = (ROOT / "Data" / "processed" / "hourly_2026"
             / "20261015T104603847132Z" / "combined_hourly_2026.csv")

ENERGY = "da_price_no2_eur_mwh"
RESERVES = {"up": "mfrr_up_price_eur_mw", "down": "mfrr_down_price_eur_mw"}
MIN_COVERAGE = 0.95
HOURS_PER_WEEK = 168
MIN_PAIRS = int(np.ceil(MIN_COVERAGE * HOURS_PER_WEEK))  # 160 av 168

# 2) Les data. Sjekk at filene finnes og at kolonnene er riktige.
parts = []
for path in (FILE_2024_2025, FILE_2026):
    if not path.is_file():
        raise FileNotFoundError(
            f"Finner ikke filen:\n{path}\n"
            "Sjekk FILE_2024_2025 og FILE_2026 øverst i skriptet."
        )
    part = pd.read_csv(path, usecols=["time_utc", ENERGY, *RESERVES.values()])
    part["time_utc"] = pd.to_datetime(part["time_utc"], utc=True, errors="raise")
    for col in (ENERGY, *RESERVES.values()):
        part[col] = pd.to_numeric(part[col], errors="coerce")
    parts.append(part)

# Sorter og fjern eventuelle doble tidsstempler mellom filene.
hourly = (pd.concat(parts, ignore_index=True)
          .sort_values("time_utc")
          .drop_duplicates("time_utc", keep="first"))

# 3) Finn ISO-år og ISO-uke i norsk tid.
# ISO-uke 1 i 2025 starter mandag 30. desember 2024.
local_time = hourly["time_utc"].dt.tz_convert("Europe/Oslo")
iso = local_time.dt.isocalendar()
hourly["year"] = iso.year.astype(int)
hourly["week"] = iso.week.astype(int)

# 4) Lag ukesgjennomsnitt. Vi bruker bare timer hvor BEGGE prisene finnes.
# Opp- og nedregulering kan ha forskjellig antall gyldige prispar.
rows = []
for (year, week), group in hourly.groupby(["year", "week"], sort=True):
    if year not in (2024, 2025, 2026) or week > 52:
        continue
    record = {"year": year, "week": week, "hours_in_file": len(group)}
    for direction, reserve_col in RESERVES.items():
        pairs = group[[ENERGY, reserve_col]].dropna()
        n = len(pairs)
        record[f"n_pairs_{direction}"] = n
        record[f"coverage_{direction}"] = n / HOURS_PER_WEEK
        record[f"valid_{direction}"] = n >= MIN_PAIRS
        # Disse gjennomsnittene er fra de samme n timeparene.
        record[f"energy_{direction}"] = pairs[ENERGY].mean()
        record[f"reserve_{direction}"] = pairs[reserve_col].mean()
    rows.append(record)

weekly = pd.DataFrame(rows).sort_values(["year", "week"])
weekly.to_csv(OUT / "historical_weekly_mfrr_prices.csv", index=False)

# 5) Enkel lineær regresjon: reservepris = konstant + beta * energipris.
# 2025 er hovedperioden; de andre er bare sammenligningsgrunnlag.
periods = {
    "2025": [2025],
    "2024": [2024],
    "2026_partial": [2026],
    "2024_2025": [2024, 2025],
}
results = []
for period, years in periods.items():
    for direction in RESERVES:
        valid_rows = weekly.loc[
            weekly["year"].isin(years) & weekly[f"valid_{direction}"],
            [f"energy_{direction}", f"reserve_{direction}"]
        ].dropna()
        x = valid_rows[f"energy_{direction}"].to_numpy(dtype=float)
        y = valid_rows[f"reserve_{direction}"].to_numpy(dtype=float)
        if len(x) < 3 or np.std(x) == 0:
            print(f"For få gyldige uker til regresjon: {period}, {direction}")
            continue
        beta, intercept = np.polyfit(x, y, deg=1)
        r = np.corrcoef(x, y)[0, 1] if np.std(y) > 0 else np.nan
        results.append({
            "period": period,
            "direction": direction,
            "n_weeks": len(x),
            "pearson_r": r,
            "beta": beta,
            "intercept": intercept,
            "mean_energy": x.mean(),
            "mean_reserve": y.mean(),
        })

regression = pd.DataFrame(results)
regression.to_csv(OUT / "mfrr_regression_coefficients.csv", index=False)

# 6) Lag deterministisk reservepris for uke 1-52 fra 2025 ALENE.
# Vi bruker bare uker med minst 95 % gyldige timepar.
# Hvis en uke mangler, interpolerer vi mellom nabouker.
# Dette er en enkel utfylling, IKKE en observert pris.
profile = pd.DataFrame({"week": range(1, 53)})
for direction in RESERVES:
    valid_2025 = weekly.loc[
        (weekly["year"] == 2025) & weekly[f"valid_{direction}"],
        ["week", f"reserve_{direction}"]
    ].set_index("week")[f"reserve_{direction}"]

    observed = profile["week"].map(valid_2025).astype(float)
    profile[f"mfrr_{direction}_observed_2025"] = observed
    profile[f"mfrr_{direction}_interpolated"] = observed.isna()
    # Interpoler inne i året; eventuelle endepunkter får nærmeste verdi.
    filled = observed.interpolate(method="linear", limit_direction="both")
    if filled.isna().any():
        raise ValueError(f"Kan ikke lage referansepris for mFRR {direction}: ingen gyldige uker.")
    profile[f"mfrr_{direction}_baseline"] = filled

profile.to_csv(OUT / "mfrr_deterministic_weekly_baseline.csv", index=False)

# 7) Skriv ut resultater og hvilke uker som eventuelt er interpolert.
print("\nREGRESJON BASERT PÅ UKESPRISER (95 % DEKNING)")
print(regression[["period", "direction", "n_weeks", "pearson_r", "beta"]]
      .round(3).to_string(index=False))
print("\nHovedmodell: 2025")
for direction in RESERVES:
    missing = profile.loc[profile[f"mfrr_{direction}_interpolated"], "week"].tolist()
    print(f"mFRR {direction}: {52-len(missing)} observerte referanseuker, "
          f"{len(missing)} interpolerte: {missing}")

# 8) Enkel figur: sammenlign regresjonshelninger fra ulike perioder.
fig, ax = plt.subplots(figsize=(8, 4.5))
order = ["2024", "2025", "2026_partial", "2024_2025"]
for direction, marker in (("up", "o"), ("down", "s")):
    subset = regression.loc[regression["direction"] == direction].set_index("period")
    values = [subset.loc[p, "beta"] if p in subset.index else np.nan for p in order]
    ax.plot(order, values, marker=marker, label=f"mFRR {direction}")
ax.axhline(0, color="gray", linewidth=1)
ax.set_xlabel("Estimeringsperiode")
ax.set_ylabel("Regresjonskoeffisient β")
ax.set_title("Ukentlig energipris og mFRR-kapasitetspris")
ax.legend()
ax.grid(alpha=0.2)
fig.tight_layout()
fig.savefig(OUT / "mfrr_regression_beta_comparison.png", dpi=180)
plt.close(fig)

print("\nLagret i:", OUT)
