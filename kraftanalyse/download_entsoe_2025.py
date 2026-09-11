"""Hent 2025 uten Pandas-klientens ekstra døgn og inklusive sluttgrense."""
from .config import ROOT, load_config
from .fetch import fetch_all, json_write
from .intervals import aggregate


def download_data(products=None, *, offline=False, chunk_days=14):
    """Skriv råintervaller, timefiler og dekning; returner 2 ved manglende timer.

    Kommandolinjen håndteres i analyse_2025.py. Denne funksjonen kan også
    gjenbrukes fra Python uten å lese prosessens kommandolinjeargumenter.
    """
    if not 1 <= chunk_days <= 14:
        raise ValueError("chunk_days må være mellom 1 og 14.")
    cfg = load_config(ROOT / "configs" / "no2_2025.json")
    cfg["chunk_days"] = chunk_days
    if products is not None:
        cfg["products"] = products
    cfg["output"] = ROOT / "outputs" / "review_2025" / "downloads" / "_".join(cfg["products"])
    results = fetch_all(cfg, offline=offline, workers=2)
    output = ROOT / "Data" / "processed"
    native = ROOT / "Data" / "interim" / "NO_2_2025"
    output.mkdir(parents=True, exist_ok=True)
    native.mkdir(parents=True, exist_ok=True)
    names = {"da_price": "day_ahead_no2_2025_hourly.csv", "wind_actual": "wind_actual_no2_2025_hourly.csv",
             "wind_forecast": "wind_forecast_no2_2025_hourly.csv"}
    coverage = []
    for spec, intervals, manifest in results:
        # Intervaller kan ha ulik lengde. aggregate bruker tidsvekting og
        # lar timer med utilstrekkelig grunnlag stå som manglende verdier.
        series = aggregate(intervals, cfg["start_ts"], cfg["end_ts"], "1h")
        series.name = spec["column"]
        series.index.name = "timestamp"
        intervals.to_csv(native / f"{spec['column']}_intervals.csv", index=False)
        destination = output / names[spec["product"]]
        if series.isna().any():
            destination = destination.with_name(destination.stem + "_partial.csv")
        series.to_csv(destination)
        row = dict(variable=spec["column"], expected=len(series), available=int(series.count()),
                   missing=int(series.isna().sum()), path=str(destination),
                   failed_chunks=sum(r.get("status") not in {"downloaded", "legacy_csv"} for r in manifest))
        coverage.append(row)
        print(f"{spec['column']}: {series.count()}/{len(series)} timer. Lagret {destination.name}", flush=True)
    json_write(cfg["output"] / "coverage.json", coverage)
    if any(row["missing"] for row in coverage):
        print("Ufullstendig datasett: se coverage.json og download_manifest.json. Kjør igjen for å forsøke manglende uttak.", flush=True)
        return 2
    return 0


