"""Resolve only 29 April in the frozen 2026 snapshot using Statnett corroboration.

Run: python scripts/reconcile_afrr_2026.py
The original snapshot and source responses are never edited.
"""
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from kraftanalyse.config import ROOT
from kraftanalyse.hourly_data import read_statnett, timestamps, number
from kraftanalyse.reserve_dataset import quality_table


def run():
    snapshot = "20261015T104603847132Z"
    base = ROOT / f"outputs/data_quality/hourly_2026/{snapshot}"
    original = ROOT / f"Data/processed/hourly_2026/{snapshot}/combined_hourly_2026.csv"
    statnett = ROOT / "Data/raw/statnett/OtherReserves-aFRR-CM-2026.xlsx"
    expected = json.loads((base / "statnett_crosscheck/sources.json").read_text(encoding="utf-8"))
    report = json.loads((base / "qa.json").read_text(encoding="utf-8"))
    hashes = {**report["source_files"], **expected}
    for name, digest in hashes.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Source changed since validation: {name}")
    raw = read_statnett(statnett, "Datetime Start")
    raw = raw.loc[raw["Elspot Area"].eq("NO2")].copy()
    raw["time_utc"] = timestamps(raw["Datetime Start"])
    raw["direction"] = raw.Direction.str.lower()
    raw["price"] = number(raw["Price (EUR/MW)"])
    raw["volume"] = number(raw["Volume (MW)"])
    assert not raw.duplicated(["time_utc", "direction"]).any()
    assert (timestamps(raw["Datetime End"])-raw.time_utc).eq(pd.Timedelta(hours=1)).all()
    # Candidate values were recorded by the production parser from these hashed ZIPs.
    candidates = pd.DataFrame([row for issue in report["issues"] if issue.get("family") == "afrr"
                               for row in issue.get("excluded_conflicts", [])])
    candidates["time_utc"] = pd.to_datetime(candidates.time_utc, utc=True)
    candidates = candidates.merge(raw[["time_utc", "direction", "price", "volume"]],
                                  on=["time_utc", "direction"], validate="many_to_one")
    matched = candidates.loc[(candidates.price_eur_mw-candidates.price).abs().le(1e-8) &
                             (candidates.volume_mw-candidates.volume).abs().le(1e-8)]
    assert not matched.duplicated(["time_utc", "direction"]).any(), "Match must be unique"
    hours = pd.date_range("2026-04-29", "2026-04-30", tz="Europe/Oslo", freq="h", inclusive="left").tz_convert("UTC")
    keys = pd.MultiIndex.from_product([hours, ["up", "down"]], names=["time_utc", "direction"])
    matched = matched.set_index(["time_utc", "direction"])
    assert set(matched.index) == set(keys), "Expected exactly the 48 verified hour/direction pairs"
    before = pd.read_csv(original, index_col="time_utc")
    before.index = pd.to_datetime(before.index, utc=True)
    result = before.copy()
    changes = []
    for (time, direction), row in matched.iterrows():
        for field in ("price_eur_mw", "volume_mw"):
            column = f"afrr_{direction}_{field}"
            assert pd.isna(before.loc[time, column]), "Never replace an observed value"
            result.loc[time, column] = row[field]
            changes.append(dict(time_utc=time, time_local=time.tz_convert("Europe/Oslo"), variable=column,
                                previous_value=None, value=row[field],
                                source="ENTSO-E candidate corroborated by Statnett",
                                selection="Unique joint price and volume match; not interpolation"))
    pd.testing.assert_frame_equal(result.where(before.notna()), before)
    assert len(changes) == 96 and not result.isna().any().any()
    for direction in ("up", "down"):
        flag = f"afrr_{direction}_source"
        result[flag] = "ENTSO-E"
        result.loc[hours, flag] = "ENTSO-E candidate corroborated by Statnett"
    destination = original.parent / "combined_hourly_2026_reconciled.csv"
    out = base / "statnett_reconciled"
    out.mkdir(exist_ok=True)
    result.to_csv(destination)
    pd.DataFrame(changes).to_csv(out / "filled_observations.csv", index=False)
    numeric = result[before.select_dtypes("number").columns]
    quality = quality_table(numeric, dict(day_ahead=[900], mfrr=[3600], afrr=[3600]))
    quality.to_csv(out / "coverage.csv", index=False)
    (out / "provenance.json").write_text(json.dumps(dict(source_hashes=hashes,
        candidate_manifest=str(base / "qa.json"), candidate_manifest_sha256=hashlib.sha256((base / "qa.json").read_bytes()).hexdigest(),
        output=str(destination), output_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
        filled_cells=96, delivery_hours=24, directions=["up", "down"],
        method="Unique joint price/volume candidate matching Statnett within absolute tolerance 1e-8",
        original_observations_unchanged=True), indent=2), encoding="utf-8")
    for name, digest in hashes.items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
    print(quality[["variable", "observations", "missing", "coverage_pct"]].to_string(index=False))
    print("Filled 96 missing cells across 24 hours; existing observations and source hashes unchanged.")
    print(destination)


if __name__ == "__main__":
    run()
