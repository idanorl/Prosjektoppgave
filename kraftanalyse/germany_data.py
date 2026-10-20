"""DE-LU day-ahead only: immutable source snapshots and native delivery intervals."""
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from entsoe.mappings import Area

from .config import ROOT
from .fetch import fetch_one, json_write
from .intervals import clean_intervals, parse_xml

TZ = "Europe/Berlin"
EIC = "10Y1001A1001A82H"
TRANSITION = pd.Timestamp("2025-10-01", tz=TZ).tz_convert("UTC")
SPEC = dict(product="da_price", method="query_day_ahead_prices", args=["DE_LU"],
            kwargs={"sequence": 1}, column="day_ahead_de_lu", unit="EUR/MWh", basis="day_ahead",
            expected_domain=EIC)


def date_bounds(now=None):
    """Exclude today's deliveries, even if their prices are already published."""
    now = pd.Timestamp.now(tz=TZ) if now is None else pd.Timestamp(now).tz_convert(TZ)
    start = pd.Timestamp("2024-01-01", tz=TZ).tz_convert("UTC")
    end = now.normalize().tz_convert("UTC")
    if end <= start:
        raise ValueError("No completed delivery days since 2024-01-01.")
    return start, end


def expected_grid(start, end):
    """Published market transition defines expected coverage, never filled values."""
    parts = []
    for left, right, minutes in ((start, min(end, TRANSITION), 60),
                                  (max(start, TRANSITION), end, 15)):
        if left < right:
            index = pd.date_range(left, right, freq=f"{minutes}min", inclusive="left")
            parts.append(pd.DataFrame(dict(start=index, end=index+pd.Timedelta(minutes=minutes))))
    return pd.concat(parts, ignore_index=True)


def native_intervals(frame):
    """Expand only explicit A03 step coverage at its published resolution; no gap filling."""
    rows = []
    for row in frame.itertuples(index=False):
        step = pd.Timedelta(seconds=row.resolution_s)
        if row.resolution_s not in (900, 3600) or (row.end-row.start) % step:
            raise ValueError("Unexpected or unaligned source resolution; inspect raw XML.")
        if row.start.value % step.value:
            raise ValueError("Source interval is not aligned to its resolution.")
        for start in pd.date_range(row.start, row.end, freq=step, inclusive="left"):
            rows.append(dict(start=start, end=start+step, value=row.value,
                             resolution_s=row.resolution_s))
    return clean_intervals(pd.DataFrame(rows, columns=["start", "end", "value", "resolution_s"]))


def coverage(frame, start, end):
    expected = expected_grid(start, end)
    paired = expected.merge(frame[["start", "end", "value"]], on=["start", "end"], how="left", validate="one_to_one")
    paired["local_date"] = paired.start.dt.tz_convert(TZ).dt.date.astype(str)
    daily = paired.groupby("local_date").agg(expected_intervals=("start", "size"), valid_intervals=("value", "count"))
    daily["coverage_pct"] = 100*daily.valid_intervals/daily.expected_intervals
    missing = paired.loc[paired.value.isna(), ["start", "end"]]
    return daily, missing


def inspect_raw(path):
    """Audit points before the shared parser deduplicates identical intervals."""
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    if root.findtext("type") != "A44":
        raise ValueError("Expected A44 price document.")
    points = []
    for ts in root.findall(".//TimeSeries"):
        if ts.findtext("businessType") != "A62":
            raise ValueError("Unexpected price business type; inspect source before continuing.")
        if ts.findtext("classificationSequence_AttributeInstanceComponent.position") != "1":
            raise ValueError("Expected SDAC sequence 1; do not mix separate auctions.")
        for period in ts.findall("Period"):
            begin = pd.Timestamp(period.findtext("timeInterval/start"))
            step = pd.Timedelta(period.findtext("resolution"))
            for p in period.findall("Point"):
                points.append(dict(start=begin+(int(p.findtext("position"))-1)*step,
                    resolution_s=step.total_seconds(), price=p.findtext("price.amount"),
                    source_file=str(path.relative_to(ROOT))))
    return points


def run(offline=False, snapshot=None):
    # Verify the installed client mapping before any request is possible.
    if Area.DE_LU.value != EIC:
        raise ValueError("Installed DE_LU mapping differs from verified ENTSO-E EIC.")
    if offline and not snapshot:
        raise ValueError("Offline requires --snapshot.")
    if snapshot and not re.fullmatch(r"\d{8}T\d{12}Z", snapshot):
        raise ValueError("Invalid snapshot ID.")
    resume = snapshot is not None
    snapshot = snapshot or pd.Timestamp.now(tz="UTC").strftime("%Y%m%dT%H%M%S%fZ")
    raw = ROOT / "Data/raw/germany/entsoe" / snapshot
    settings = raw / "snapshot.json"
    if resume:
        saved = json.loads(settings.read_text(encoding="utf-8"))
        if saved["area_eic"] != EIC or saved["product"] != "A44 day-ahead" or saved.get("sequence") != 1:
            raise ValueError("Snapshot product/area mismatch.")
        start, end = pd.Timestamp(saved["start_utc"]), pd.Timestamp(saved["end_exclusive_utc"])
    else:
        start, end = date_bounds()
        raw.mkdir(parents=True, exist_ok=False)
        json_write(settings, dict(source="ENTSO-E", retrieval_started_utc=pd.Timestamp.now(tz="UTC"),
            start_utc=start, end_exclusive_utc=end, timezone=TZ, bidding_zone="DE-LU",
            area_eic=EIC, product="A44 day-ahead", sequence=1, auction="SDAC", chunk_days=14, snapshot=snapshot))
    interim = ROOT / "Data/interim/germany" / snapshot
    processed = ROOT / "Data/processed/germany" / snapshot
    qa = ROOT / "outputs/germany/quality" / snapshot
    for folder in (interim, processed, qa):
        folder.mkdir(parents=True, exist_ok=True)
    print(f"Snapshot: {snapshot}; UTC [{start}, {end})", flush=True)
    cfg = dict(area="DE_LU", raw_root=raw, start_ts=start, end_ts=end,
               chunk_days=14, allow_legacy=False)
    # Independent year folders allow the same modest concurrency as fetch_all,
    # without concurrent writes to a shared latest_attempt.json.
    def fetch_year(year):
        left = max(start, pd.Timestamp(f"{year}-01-01", tz=TZ).tz_convert("UTC"))
        right = min(end, pd.Timestamp(f"{year+1}-01-01", tz=TZ).tz_convert("UTC"))
        return fetch_one(dict(cfg, start_ts=left, end_ts=right, raw_root=raw / str(year)), SPEC, offline)
    years = range(start.tz_convert(TZ).year, (end-pd.Timedelta(seconds=1)).tz_convert(TZ).year+1)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(fetch_year, years))
    parsed = clean_intervals(pd.concat([r[1] for r in results], ignore_index=True))
    manifest = [m for r in results for m in r[2]]
    json_write(qa / "download_manifest.json", manifest)
    parsed.to_csv(interim / "day_ahead_intervals.csv", index=False)
    raw_points, inventory = [], {}
    for path in sorted(raw.rglob("*.xml")):
        raw_points.extend(inspect_raw(path))
        inventory[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    points = pd.DataFrame(raw_points, columns=["start", "resolution_s", "price", "source_file"])
    duplicates = points.loc[points.duplicated(["start", "resolution_s"], keep=False)]
    duplicates.to_csv(qa / "duplicate_intervals.csv", index=False)
    duplicate_groups = duplicates.groupby(["start", "resolution_s"])
    conflicting_groups = int(duplicate_groups.price.nunique(dropna=False).gt(1).sum())
    frame = native_intervals(parsed)
    expected = expected_grid(start, end)
    unexpected = frame.merge(expected, on=["start", "end"], how="left", indicator=True)
    unexpected = unexpected.loc[unexpected._merge.eq("left_only")]
    unexpected.to_csv(qa / "unexpected_intervals.csv", index=False)
    daily, missing = coverage(frame, start, end)
    daily.to_csv(qa / "daily_coverage.csv")
    missing.to_csv(qa / "missing_intervals.csv", index=False)
    table = frame.rename(columns=dict(start="delivery_start_utc", end="delivery_end_utc", value="price_eur_mwh"))
    table["delivery_start_local"] = table.delivery_start_utc.dt.tz_convert(TZ).astype(str)
    table["delivery_end_local"] = table.delivery_end_utc.dt.tz_convert(TZ).astype(str)
    table["resolution_minutes"] = table.pop("resolution_s")/60
    table["unit"], table["bidding_zone"], table["area_eic"] = "EUR/MWh", "DE-LU", EIC
    table.to_csv(processed / "day_ahead_de_lu.csv", index=False)
    # Inspect actual DST days and the market-resolution boundary without altering them.
    dates = pd.to_datetime(daily.index)
    midnight = dates.tz_localize(TZ)
    next_midnight = (dates+pd.Timedelta(days=1)).tz_localize(TZ)
    hours = (next_midnight-midnight).total_seconds()/3600
    checks = daily.loc[(hours != 24) | daily.index.isin(["2025-09-30", "2025-10-01", "2025-10-02"])].copy()
    checks.to_csv(qa / "transition_checks.csv")
    examples = []
    for day in ("2024-01-15", "2025-09-30", "2025-10-01", "2026-01-15"):
        match = table.loc[table.delivery_start_utc.eq(pd.Timestamp(day+" 12:00", tz=TZ).tz_convert("UTC"))]
        if len(match):
            example = match.iloc[0].to_dict()
            files = points.loc[points.start.eq(example["delivery_start_utc"]), "source_file"].unique()
            example["raw_files"] = ";".join(files)
            examples.append(example)
    pd.DataFrame(examples).to_csv(qa / "source_examples.csv", index=False)
    complete = daily.index[daily.coverage_pct.eq(100)]
    issues = [m for m in manifest if m.get("status") != "downloaded"]
    report = dict(snapshot=snapshot, requested_start_utc=start, requested_end_exclusive_utc=end,
        first_observation=frame.start.min(), last_observation=frame.start.max(),
        last_delivery_end=frame.end.max(), latest_complete_local_date=complete[-1] if len(complete) else None,
        observations=len(frame), valid_prices=int(frame.value.notna().sum()),
        resolution_minutes=sorted(table.resolution_minutes.unique().tolist()),
        missing_intervals=len(missing), duplicate_source_rows=len(duplicates),
        duplicate_source_groups=len(duplicate_groups),
        redundant_source_rows=len(duplicates)-len(duplicate_groups),
        conflicting_source_price_groups=conflicting_groups,
        processed_duplicate_intervals=int(frame.duplicated(["start", "end"]).sum()),
        unexpected_intervals=len(unexpected), minimum_price=frame.value.min(), maximum_price=frame.value.max(),
        unit="EUR/MWh", bidding_zone="DE-LU", area_eic=EIC, auction="SDAC", sequence=1, source_files=inventory,
        request_issues=issues, method="Native intervals; no interpolation or aggregation. Explicit A03 steps expanded at source resolution.")
    json_write(qa / "summary.json", report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("source_files", "request_issues")}, indent=2, default=str))
    print("Source examples:\n", pd.DataFrame(examples).to_string(index=False))
    print("QA:", qa, "\nCSV:", processed / "day_ahead_de_lu.csv", flush=True)
    return 2 if len(missing) or len(unexpected) or conflicting_groups or issues else 0
