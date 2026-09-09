from pathlib import Path

import pandas as pd


# -----------------------------
# 1. Filstier
# -----------------------------

input_file = Path(
    "Data/raw/nve/hydrologiske_data.xlsx"
)

output_folder = Path(
    "Data/processed"
)

output_folder.mkdir(
    parents=True,
    exist_ok=True
)

output_file = output_folder / (
    "nve_hydrology_no2_2025.csv"
)


# -----------------------------
# 2. Les rådata
# -----------------------------

df = pd.read_excel(input_file)


# -----------------------------
# 3. Filtrer til NO2 og 2025
# -----------------------------

df = df[
    (df["Område"] == "NO2")
    & (df["År"] == 2025)
].copy()


# -----------------------------
# 4. Velg relevante kolonner
# -----------------------------

df = df[
    [
        "Område",
        "År",
        "Uke",
        (
            "Nyttbart tilsig "
            "(produksjonsdata og magasinstatistikk, "
            "brukes f.o.m. 2015)"
        ),
        "Hydrologisk balanse",
        "Magasinavvik",
    ]
].copy()


# -----------------------------
# 5. Gi enklere kolonnenavn
# -----------------------------

df = df.rename(
    columns={
        "Område": "area",
        "År": "year",
        "Uke": "week",
        (
            "Nyttbart tilsig "
            "(produksjonsdata og magasinstatistikk, "
            "brukes f.o.m. 2015)"
        ): "useful_inflow",
        "Hydrologisk balanse": "hydrological_balance",
        "Magasinavvik": "reservoir_deviation",
    }
)


# -----------------------------
# 6. Rydd datatyper
# -----------------------------

df["year"] = df["year"].astype(int)
df["week"] = df["week"].astype(int)


# -----------------------------
# 7. Sorter og kontroller
# -----------------------------

df = df.sort_values(
    ["year", "week"]
).reset_index(drop=True)

print("\nProsessert datasett:")
print(df.head(10))

print("\nAntall rader:")
print(len(df))

print("\nManglende verdier:")
print(df.isna().sum())


# -----------------------------
# 8. Lagre
# -----------------------------

df.to_csv(
    output_file,
    index=False
)

print(f"\nLagret til: {output_file}")