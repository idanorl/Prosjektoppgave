"""Collect NO2 reserve capacity and day-ahead data, without analytical outputs.

Reuses the verified source parsers. New runs create a source snapshot; resuming
or rebuilding a snapshot uses its frozen date bounds. Existing years are untouched.
"""
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np
import pandas as pd

from .config import ROOT, CATALOG
from .fetch import fetch_one, json_write
from .intervals import aggregate
from .reserve_capacity import DOMAIN, PROCESSES, download_capacity

TZ = "Europe/Oslo"
DA = "da_price_no2_eur_mwh"


def source_metadata(raw):
    """Inspect published fields, including responses rejected by the existing parser."""
    rows = []
    for path in sorted(raw.rglob("*")):
        if path.suffix == ".xml":
            documents = [(path.name, path.read_bytes())]
        elif path.suffix == ".zip":
            with ZipFile(path) as archive:
                documents = [(name, archive.read(name)) for name in archive.namelist() if name.endswith(".xml")]
        else:
            continue
        for name, payload in documents:
            root = ET.fromstring(payload)
            for node in root.iter():
                node.tag = node.tag.split("}")[-1]
            family = "mfrr" if "capacity_mfrr" in str(path) else "afrr" if "capacity_afrr" in str(path) else "day_ahead"
            tags = ("resolution", "currency_Unit.name", "quantity_Measure_Unit.name", "price_Measure_Unit.name",
                    "flowDirection.direction", "businessType", "type_MarketAgreement.type", "curveType")
            row = dict(file=str(path.relative_to(ROOT)), member=name, product=family,
                       document=root.findtext("type"), process=root.findtext("process.processType"))
            for tag in tags:
                row[tag] = ";".join(sorted({node.text for node in root.iter(tag) if node.text}))
            row["domains"] = ";".join(sorted({node.text for node in root.iter() if node.tag.endswith("Domain.mRID") and node.text}))
            rows.append(row)
    return pd.DataFrame(rows)


def date_bounds(year, now=None):
    """Exclusive end: local midnight today, capped at the end of a past year."""
    now = pd.Timestamp.now(tz=TZ) if now is None else pd.Timestamp(now).tz_convert(TZ)
    start = pd.Timestamp(year=year, month=1, day=1, tz=TZ)
    end = min(now.normalize(), pd.Timestamp(year=year+1, month=1, day=1, tz=TZ))
    if end <= start:
        raise ValueError("No completed local day in the selected year.")
    return start.tz_convert("UTC"), end.tz_convert("UTC")


def quality_table(table, resolutions):
    """Coverage uses the requested elapsed calendar, not just first-to-last values."""
    rows = []
    local = table.index.tz_convert(TZ)
    for column in table:
        values = table[column]
        valid = values.dropna()
        daily = values.groupby(local.date).count()
        expected_daily = pd.Series(1, index=local).groupby(local.date).sum()
        complete_days = daily.index[daily.eq(expected_daily)]
        price = "price" in column
        family = "day_ahead" if column == DA else column.split("_")[0]
        rows.append(dict(variable=column, source="ENTSO-E", product=family,
            direction="not_applicable" if column == DA else column.split("_")[1], area="NO2",
            unit="EUR/MWh" if column == DA else "EUR/MW per delivery hour" if price else "MW",
            original_resolution_seconds=";".join(map(str, resolutions.get(family, []))),
            processed_resolution="1h", first_timestamp_utc=valid.index.min(),
            last_timestamp_utc=valid.index.max(),
            last_interval_end_utc=valid.index.max()+pd.Timedelta(hours=1) if len(valid) else pd.NaT,
            latest_complete_local_date=str(complete_days[-1]) if len(complete_days) else None,
            observations=len(valid), expected_observations=len(values), missing=values.isna().sum(),
            missing_within_observed_span=int(values.loc[valid.index.min():valid.index.max()].isna().sum()) if len(valid) else None,
            missing_after_last_observation=int((values.index > valid.index.max()).sum()) if len(valid) else None,
            coverage_pct=100*values.notna().mean(), minimum=valid.min(), maximum=valid.max(),
            negative_values=int(values.lt(0).sum()), duplicate_timestamps=int(table.index.duplicated().sum())))
    return pd.DataFrame(rows)


def run(year, offline=False, snapshot=None):
    if offline and not snapshot:
        raise ValueError("Offline rebuild requires --snapshot from an earlier run.")
    if snapshot and not re.fullmatch(r"\d{8}T\d{6}\d{6}Z", snapshot):
        raise ValueError("Invalid snapshot ID.")
    base = ROOT / f"Data/raw/entsoe_hourly_{year}"
    resume = snapshot is not None
    snapshot = snapshot or pd.Timestamp.now(tz="UTC").strftime("%Y%m%dT%H%M%S%fZ")
    raw = base / snapshot
    settings = raw / "snapshot.json"
    if offline or resume:
        saved = json.loads(settings.read_text(encoding="utf-8"))
        start, end = pd.Timestamp(saved["start_utc"]), pd.Timestamp(saved["end_exclusive_utc"])
    else:
        start, end = date_bounds(year)
        raw.mkdir(parents=True, exist_ok=False)
        json_write(settings, dict(year=year, start_utc=start, end_exclusive_utc=end,
                   timezone=TZ, chunk_days=14, snapshot=snapshot))
    interim = ROOT / f"Data/interim/hourly_{year}" / snapshot
    processed = ROOT / f"Data/processed/hourly_{year}" / snapshot
    qa_folder = ROOT / f"outputs/data_quality/hourly_{year}" / snapshot
    for folder in (interim, processed, qa_folder):
        folder.mkdir(parents=True, exist_ok=True)
    cfg = dict(area="NO_2", raw_root=raw, start_ts=start, end_ts=end, chunk_days=14, allow_legacy=False)
    index = pd.date_range(start, end, freq="h", inclusive="left", name="time_utc")
    table = pd.DataFrame(index=index)
    manifests, resolutions = [], {}
    method, kwargs, _, unit, basis = CATALOG["da_price"]
    spec = dict(product="da_price", method=method, args=["NO_2"], kwargs=kwargs,
                column=DA, unit=unit, basis=basis, expected_domain=DOMAIN)
    print(f"Snapshot {snapshot}; requested local period: {start.tz_convert(TZ)} to {end.tz_convert(TZ)} exclusive", flush=True)
    _, intervals, records = fetch_one(cfg, spec, offline)
    manifests.extend(records)
    intervals.to_csv(interim / "day_ahead_intervals.csv", index=False)
    table[DA] = aggregate(intervals, start, end)
    resolutions["day_ahead"] = sorted(intervals.resolution_s.unique().tolist())
    json_write(qa_folder / "download_manifest.json", manifests)
    for family in ("mfrr", "afrr"):
        frame, records = download_capacity(cfg, family, offline)
        manifests.extend(records)
        frame.to_csv(interim / f"capacity_{family}.csv", index=False)
        # parse_capacity rejects non-hourly products: never silently resample their prices.
        resolutions[family] = [3600] if len(frame) else []
        for direction in ("up", "down"):
            part = frame.loc[frame.direction.eq(direction)].set_index("time_utc")
            for field in ("price_eur_mw", "volume_mw"):
                table[f"{family}_{direction}_{field}"] = part[field].reindex(index)
        json_write(qa_folder / "download_manifest.json", manifests)
    published = source_metadata(raw)
    published.to_csv(qa_folder / "source_response_fields.csv", index=False)
    for family in ("day_ahead", "mfrr", "afrr"):
        if not published.empty:
            periods = published.loc[published["product"].eq(family), "resolution"]
            resolutions[family] = sorted({pd.Timedelta(r).total_seconds() for values in periods for r in values.split(";") if r})
    if table.index.has_duplicates or np.isinf(table.to_numpy()).any():
        raise ValueError("Duplicate timestamps or infinite values in output.")
    quality = quality_table(table, resolutions)
    quality.to_csv(qa_folder / "coverage.csv", index=False)
    missing = table.isna().rename_axis(columns="variable").stack()
    missing.loc[missing].reset_index()[["time_utc", "variable"]].to_csv(qa_folder / "missing_intervals.csv", index=False)
    daily = table.notna().groupby(table.index.tz_convert(TZ).date).sum()
    daily.index.name = "local_date"
    daily["expected_hours"] = pd.Series(1, index=index).groupby(index.tz_convert(TZ).date).sum()
    daily.to_csv(qa_folder / "daily_coverage.csv")
    daily.loc[daily.drop(columns="expected_hours").lt(daily.expected_hours, axis=0).any(axis=1)].to_csv(
        qa_folder / "incomplete_days.csv")
    historical = ROOT / "outputs/hourly_2024_2025/tables/column_sources.json"
    previous = json.loads(historical.read_text(encoding="utf-8")) if historical.exists() else {}
    comparison = []
    for row in quality.to_dict("records"):
        old = previous.get(row["variable"], {})
        comparison.append(dict(variable=row["variable"], historical_source=old.get("source"),
            source_matches=old.get("source") == row["source"], unit_matches=old.get("unit") == row["unit"],
            area_matches=old.get("area") == "NO2", original_resolution_seconds=row["original_resolution_seconds"],
            historical_resolution=old.get("native_resolution", old.get("native_resolution_seconds")),
            market_rules="TO VERIFY: identical validated response fields do not establish unchanged market rules"))
    pd.DataFrame(comparison).to_csv(qa_folder / "schema_comparison.csv", index=False)
    table.insert(0, "time_local", index.tz_convert(TZ).astype(str))
    destination = processed / f"combined_hourly_{year}.csv"
    table.to_csv(destination)
    # A manifest window, product and direction identify raw response(s) for any output hour.
    inventory = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in raw.rglob("*") if p.suffix in (".xml", ".zip")}
    issues = [r for r in manifests if r.get("status") != "downloaded"]
    report = dict(snapshot=snapshot, start_utc=start, end_exclusive_utc=end,
        source_files=inventory, products=dict(day_ahead=spec, capacity=dict(document="A81", business="B95",
             contract="A01", processes={k: PROCESSES[k] for k in ("mfrr", "afrr")}, area=DOMAIN)),
        processed_file=str(destination.relative_to(ROOT)), processed_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
        issues=issues, identical_capacity_duplicates_removed=sum(r.get("identical_duplicates_removed", 0) for r in manifests),
        missing_policy="No interpolation, fallback or zero filling; independent variable endpoints retained.",
        completeness="Coverage denominator is all requested elapsed hours. Latest complete day is per variable, not a guarantee of gap-free history.",
        validation="Source parsers reject wrong units, domains, overlap, non-hourly capacity and negative volumes. See manifest for rejected chunks/conflicts.")
    json_write(qa_folder / "qa.json", report)
    print(quality.to_string(index=False), flush=True)
    print("QA:", qa_folder, "\nProcessed:", destination, "\nNon-success chunks:", len(issues), flush=True)
    return 2 if quality.missing.gt(0).any() or issues else 0
