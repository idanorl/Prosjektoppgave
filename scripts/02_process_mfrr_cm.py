from pathlib import Path
import pandas as pd

input_file = Path("Data/raw/statnett/OtherReserves-mFRR-CM-2025.csv")
output_file = Path("Data/processed/mfrr_cm_no2_up_2025.csv")

# Les rådata
df = pd.read_csv(
    input_file,
    comment="#"
)

# Konverter tidspunkt til UTC
df["Datetime Start"] = pd.to_datetime(
    df["Datetime Start"],
    dayfirst=True,
    utc=True
)

# Velg NO2 Up
no2_up = df[
    (df["Elspot Area"] == "NO2") &
    (df["Direction"] == "Up")
].copy()

# Velg og gi nytt navn til kolonner
no2_up = no2_up[
    ["Datetime Start", "Volume (MW)", "Price (EUR/MW)"]
].rename(
    columns={
        "Datetime Start": "timestamp",
        "Volume (MW)": "mfrr_up_volume_mw",
        "Price (EUR/MW)": "mfrr_up_price_eur_mw",
    }
)

# Bruk tidspunkt som indeks
no2_up = no2_up.set_index("timestamp").sort_index()

# Komplett timeakse for leveringsåret 2025 i norsk tid,
# uttrykt som UTC
expected_hours = pd.date_range(
    start="2024-12-31 23:00:00+00:00",
    end="2025-12-31 22:00:00+00:00",
    freq="h"
)

# Legg inn de manglende tidspunktene.
# Verdiene blir NaN - IKKE 0.
no2_up = no2_up.reindex(expected_hours)

no2_up.index.name = "timestamp"

# Kvalitetskontroll
print(f"Antall timer: {len(no2_up)}")
print("\nManglende verdier:")
print(no2_up.isna().sum())

# Lagre
no2_up.to_csv(output_file)

print(f"\nLagret til: {output_file}")