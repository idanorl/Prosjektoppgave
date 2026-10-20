"""Valider brukerens Statnett- og NVE-uttak uten å endre råfilene."""
from datetime import date
import hashlib

import pandas as pd

from .config import ROOT
from .fetch import json_write

START = pd.Timestamp("2025-01-01", tz="Europe/Oslo").tz_convert("UTC")
END = pd.Timestamp("2026-01-01", tz="Europe/Oslo").tz_convert("UTC")
HOURS = pd.date_range(START, END, freq="h", inclusive="left", name="timestamp")
INFLOW = "Nyttbart tilsig (produksjonsdata og magasinstatistikk, brukes f.o.m. 2015)"


def statnett_frame(df):
    """Valider råtabellen og returner NO2 Up på hele årets UTC-timeakse.

    Skriver ingen filer. Nullpris/nullvolum beholdes; manglende timer blir NaN.
    """
    required = ["Datetime Start", "Datetime End", "Elspot Area", "Direction", "Volume (MW)", "Price (EUR/MW)"]
    if not set(required) <= set(df):
        raise ValueError("Statnett-filen mangler forventede kolonner.")
    df = df.loc[(df["Elspot Area"].astype(str).str.strip() == "NO2") &
                (df.Direction.astype(str).str.strip() == "Up"), required].copy()
    if df.empty:
        raise ValueError("Ingen NO2 Up-rader i Statnett-filen.")
    for col in ["Datetime Start", "Datetime End"]:
        if not df[col].astype(str).str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True).all():
            raise ValueError("Statnett-tidspunkter må ha eksplisitt UTC-offset.")
        df[col] = pd.to_datetime(df[col], dayfirst=True, utc=True, format="mixed")
    df = df.loc[(df["Datetime Start"] >= START) & (df["Datetime Start"] < END)]
    if df["Datetime Start"].duplicated().any():
        raise ValueError("Dupliserte Statnett-starttider: avklar revisjon/produkt før aggregering.")
    if not ((df["Datetime End"] - df["Datetime Start"]) == pd.Timedelta(hours=1)).all():
        raise ValueError("Forventet timesperioder. Andre varigheter må behandles som intervaller.")
    if not df["Datetime Start"].isin(HOURS).all():
        raise ValueError("Statnett-intervallene ligger ikke på forventet UTC-timeakse.")
    for col in ["Volume (MW)", "Price (EUR/MW)"]:
        df[col] = pd.to_numeric(df[col], errors="raise")
        if df[col].isin([float("inf"), -float("inf")]).any():
            raise ValueError("Uendelig verdi i Statnett-filen.")
    if (df["Volume (MW)"] < 0).any():
        raise ValueError("Negativ innkjøpt reservekapasitet.")
    result = df.rename(columns={"Datetime Start": "timestamp", "Volume (MW)": "mfrr_up_volume_mw",
                                "Price (EUR/MW)": "mfrr_up_price_eur_mw"}).set_index("timestamp")
    return result[["mfrr_up_volume_mw", "mfrr_up_price_eur_mw"]].sort_index().reindex(HOURS)


def process_statnett():
    """Les Statnett-råfil og skriv bearbeidet CSV samt kvalitetsrapport."""
    source = ROOT / "Data/raw/statnett/OtherReserves-mFRR-CM-2025.csv"
    result = statnett_frame(pd.read_csv(source, comment="#"))
    output = ROOT / "Data/processed/mfrr_cm_no2_up_2025.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output)
    json_write(ROOT / "outputs/review_2025/statnett_quality.json", {
        "source": str(source.relative_to(ROOT)), "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "expected_hours": len(result), "missing": result.isna().sum().to_dict(),
        "missing_timestamps_utc": result.index[result.isna().any(axis=1)].astype(str).tolist(),
        "zero_volume_hours": int((result.mfrr_up_volume_mw == 0).sum()),
        "max_price": float(result.mfrr_up_price_eur_mw.max()),
        "price_unit": "EUR/MW for observed one-hour delivery period; preserved source label",
        "source_header_warning": "Metadata mentions mFRR Up/aFRR Down. Only NO2 Up selected."})
    print(f"Statnett: {result.mfrr_up_price_eur_mw.count()}/{len(result)} timer; {output}")
    return result


def nve_frame(df, year=2025):
    """Returner 52 ISO-uker med tilsig og hydrologiske tilstander i GWh.

    Bruker produksjons-/magasindata, ikke den alternative HBV-kolonnen.
    Ukegrenser beskriver observasjonsperioden, ikke når data ble publisert.
    """
    required = {"Område", "År", "Uke", INFLOW, "Hydrologisk balanse", "Magasinavvik"}
    if not required <= set(df):
        raise ValueError("NVE-filen mangler forventede kolonner.")
    source_year = pd.to_numeric(df["År"], errors="raise")
    df = df.loc[(df["Område"].astype(str).str.strip() == "NO2") & (source_year == year)].copy()
    if df.empty:
        raise ValueError(f"Ingen NVE-data for NO2/{year}.")
    weeks = pd.to_numeric(df["Uke"], errors="raise")
    if weeks.isna().any() or not weeks.eq(weeks.round()).all() or not weeks.between(1, 52).all() or weeks.duplicated().any():
        raise ValueError(f"Ugyldige eller dupliserte ISO-uker for {year}.")
    df["week"] = weeks.astype(int)
    df = df.set_index("week").reindex(range(1, 53))
    result = pd.DataFrame({"area": "NO2", "year": year, "week": range(1, 53)})
    for raw, clean in [(INFLOW, "useful_inflow_gwh"), ("Hydrologisk balanse", "hydrological_balance_gwh"),
                       ("Magasinavvik", "reservoir_deviation_gwh")]:
        result[clean] = pd.to_numeric(df[raw], errors="raise").to_numpy()
        if result[clean].isin([float("inf"), -float("inf")]).any():
            raise ValueError("Uendelig NVE-verdi.")
    # ISO-uke er eksplisitt analysekonvensjon. Dette er ikke publiseringstid.
    starts = pd.DatetimeIndex([pd.Timestamp(date.fromisocalendar(year, w, 1), tz="Europe/Oslo") for w in range(1, 53)])
    result["week_start_utc"] = starts.tz_convert("UTC")
    result["week_end_utc"] = (starts + pd.DateOffset(weeks=1)).tz_convert("UTC")
    return result


def process_hydbal_states():
    """Direct NVE Hydrologisk balanse (GWh), with pooled 2024–2025 tertiles.

    ISO Monday starts use the same Oslo timezone as the existing NVE table.
    States describe this sample only; missing balances remain unclassified.
    """
    source = ROOT / "Data/raw/nve/hydrologiske_data.xlsx"
    checksum = hashlib.sha256(source.read_bytes()).hexdigest()
    raw = pd.read_excel(source, sheet_name="Export")
    selected = raw.loc[raw["Område"].astype(str).str.strip().eq("NO2")
                       & pd.to_numeric(raw["År"]).isin([2024, 2025])]
    duplicates = selected.loc[selected.duplicated(["År", "Uke"], keep=False), ["År", "Uke"]]
    print("Duplicate year/weeks:", duplicates.to_dict("records"))
    if not duplicates.empty:
        raise ValueError("Duplicate NO2 year/week observations; no automatic averaging.")
    table = pd.concat([nve_frame(raw, year=y) for y in (2024, 2025)], ignore_index=True)
    table = table.rename(columns={"hydrological_balance_gwh": "hydbal"})
    table["week_start"] = pd.to_datetime(table.week_start_utc, utc=True).dt.tz_convert("Europe/Oslo")
    table = table.sort_values(["year", "week"])
    lower, upper = table.hydbal.quantile([.3333, .6667], interpolation="linear")
    table["hydbal_state"] = pd.Series(pd.NA, index=table.index, dtype="string")
    table.loc[table.hydbal < lower, "hydbal_state"] = "Low"
    table.loc[(table.hydbal >= lower) & (table.hydbal < upper), "hydbal_state"] = "Medium"
    table.loc[table.hydbal >= upper, "hydbal_state"] = "High"
    assert table.week_start.is_monotonic_increasing and table.area.eq("NO2").all()
    output = ROOT / "Data/processed/no2_hydbal_states_2024_2025.csv"
    table[["year", "week", "week_start", "hydbal", "hydbal_state"]].to_csv(output, index=False)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == checksum
    print("Valid observations by year:", table.groupby("year").hydbal.count().to_dict())
    print("Missing weeks/balances:", table.loc[table.hydbal.isna(), ["year", "week"]].to_dict("records"))
    print("Min/max GWh:", table.hydbal.min(), table.hydbal.max())
    print("33.33% / 66.67% thresholds GWh:", lower, upper)
    print("State counts:", table.hydbal_state.value_counts().to_dict())
    print("Output:", output)
    return table


def process_nve():
    """Les NVE-arket Export og skriv ukedata samt kvalitetsrapport."""
    source = ROOT / "Data/raw/nve/hydrologiske_data.xlsx"
    result = nve_frame(pd.read_excel(source, sheet_name="Export"))
    output = ROOT / "Data/processed/nve_hydrology_no2_2025.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output, index=False)
    json_write(ROOT / "outputs/review_2025/nve_quality.json", {
        "source": str(source.relative_to(ROOT)), "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "expected_weeks": 52, "missing": result.isna().sum().to_dict(),
        "units": "GWh; useful inflow is energy over week, balance/deviation are states",
        "week_convention": "ISO Monday–Monday in Europe/Oslo (analysis convention)",
        "publication_timestamp": "not present: retrospective association only",
        "documentation": "https://www.nve.no/energi/analyser-og-statistikk/hydrologiske-data-til-kraftsituasjonsrapporten/"})
    print(f"NVE: {result.useful_inflow_gwh.count()}/52 uker; {output}")
    return result
