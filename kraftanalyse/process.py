"""Bygg felles UTC-tabell og dekningsrapporter fra dokumenterte intervaller."""
import pandas as pd

from .config import ROOT
from .features import build_features
from .intervals import aggregate


def build_master(results, cfg, freq):
    index = pd.date_range(cfg["start_ts"], cfg["end_ts"], freq=freq, inclusive="left")
    df = pd.DataFrame(index=index)
    catalog = []
    interim = ROOT / "Data" / "interim" / cfg["run_name"]
    interim.mkdir(parents=True, exist_ok=True)
    for spec, intervals, records in results:
        column = spec["column"]
        intervals.to_csv(interim / f"{column}.csv", index=False)
        if spec["product"] == "reservoir":
            # Ukentlig lagret energi er ikke prosent fylling og ikke timeobservasjoner.
            intervals.to_csv(cfg["output"] / "tables" / "entsoe_reservoir_weekly.csv", index=False)
            continue
        df[column] = aggregate(intervals, cfg["start_ts"], cfg["end_ts"], freq)
        catalog.append(dict(variable=column, source="ENTSO-E", data_item=spec["method"],
                            area=" → ".join(spec["args"]), unit=spec["unit"], basis=spec["basis"],
                            resolution_seconds=";".join(map(str, sorted(intervals.resolution_s.dropna().unique()))),
                            transformation=f"duration weighted mean; complete {freq} intervals only",
                            revision_status="snapshot at retrieval; prior publication vintage unknown",
                            caveat="landbasert vind B19" if "wind" in column else "actual kan inkludere estimerte/reviderte verdier",
                            legacy_csv_chunks=sum(r.get("status") == "legacy_csv" for r in records)))
    df = build_features(df, cfg)
    df.index.name = "timestamp"
    return df, pd.DataFrame(catalog)


def quality_tables(df, cfg, freq):
    rows = []
    for column in df.select_dtypes(include="number"):
        series = df[column]
        missing = series.isna()
        runs = missing.groupby((missing != missing.shift()).cumsum()).sum()
        rows.append(dict(variable=column, expected=len(series), available=int(series.count()),
                         missing_pct=100 * missing.mean(),
                         longest_gap_hours=float(runs.max() * pd.Timedelta(freq).total_seconds() / 3600),
                         first_valid=series.first_valid_index(), last_valid=series.last_valid_index(),
                         minimum=series.min(), maximum=series.max()))
    quality = pd.DataFrame(rows)
    local = df.select_dtypes(include="number").tz_convert(cfg["timezone"])
    monthly = local.notna().resample("MS").mean() * 100
    monthly.index.name = "month"
    return quality, monthly


def forecast_metrics(df):
    rows = []
    for name in ["load", "wind", "solar"]:
        actual, forecast = f"{name}_actual_MW", f"{name}_forecast_MW"
        if {actual, forecast} <= set(df):
            paired = df[[actual, forecast]].dropna()
            error = paired[actual] - paired[forecast]
            denominator = paired[actual].abs().sum()
            rows.append(dict(variable=name, n=len(paired), MAE_MW=error.abs().mean(),
                             RMSE_MW=(error.pow(2).mean()) ** 0.5, bias_actual_minus_forecast_MW=error.mean(),
                             WAPE_pct=100 * error.abs().sum() / denominator if denominator else float("nan")))
    return pd.DataFrame(rows)
