"""Skriv ut kildeoversikt for NO2/2025; endrer ingen datafiler."""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main():
    # -----------------------------
    # 1. Filsti
    # -----------------------------

    input_file = ROOT / "Data/raw/nve/hydrologiske_data.xlsx"

    if not input_file.exists():
        raise FileNotFoundError(
            f"Fant ikke filen: {input_file}"
        )


    # -----------------------------
    # 2. Les Excel-filen
    # -----------------------------

    df = pd.read_excel(input_file, sheet_name="Export")

    print("\nKolonnenavn:")
    for column in df.columns:
        print(f"- {column}")


    # -----------------------------
    # 3. Se på rådata
    # -----------------------------

    print("\nFørste 10 rader:")
    print(df.head(10))

    print("\nAntall rader totalt:")
    print(len(df))


    # -----------------------------
    # 4. Se hvilke områder som finnes
    # -----------------------------

    print("\nOmråder i datasettet:")
    print(
        df["Område"]
        .dropna()
        .astype(str)
        .unique()
    )


    # -----------------------------
    # 5. Filtrer til NO2 og 2025
    # -----------------------------

    no2_2025 = df[
        (df["Område"] == "NO2")
        & (df["År"] == 2025)
    ].copy()

    print("\nNO2 2025 - første 10 rader:")
    print(no2_2025.head(10))


    # -----------------------------
    # 6. Kontroller uker
    # -----------------------------

    print("\nAntall rader for NO2 2025:")
    print(len(no2_2025))

    print("\nUker som finnes:")
    print(
        no2_2025["Uke"]
        .sort_values()
        .tolist()
    )

    print("\nManglende ukenummer mellom min og maks:")

    if not no2_2025.empty:

        min_week = int(no2_2025["Uke"].min())
        max_week = int(no2_2025["Uke"].max())

        expected_weeks = set(
            range(min_week, max_week + 1)
        )

        actual_weeks = set(
            no2_2025["Uke"]
            .dropna()
            .astype(int)
        )

        missing_weeks = sorted(
            expected_weeks - actual_weeks
        )

        print(missing_weeks)

    else:
        print("Fant ingen data for NO2 i 2025.")


    # -----------------------------
    # 7. Kontroller manglende verdier
    # -----------------------------

    print("\nManglende verdier i NO2 2025:")
    print(
        no2_2025
        .isna()
        .sum()
    )


    # -----------------------------
    # 8. Finn relevante hydrologiske kolonner
    # -----------------------------

    print("\nKolonner som inneholder 'tilsig':")

    for column in no2_2025.columns:
        if "tilsig" in str(column).lower():
            print(f"- {column}")


    # -----------------------------
    # 9. Vis tilsigsdata
    # -----------------------------

    tilsig_columns = [
        column
        for column in no2_2025.columns
        if "tilsig" in str(column).lower()
    ]

    columns_to_show = [
        "Område",
        "År",
        "Uke",
    ] + tilsig_columns

    print("\nNO2 2025 - tilsigsdata:")
    print(
        no2_2025[
            columns_to_show
        ].head(20)
    )


if __name__ == "__main__":
    main()
