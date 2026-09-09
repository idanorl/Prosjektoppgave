"""Felles definisjoner for historiske data og senere modellscenarioer."""
import numpy as np
import pandas as pd

from .config import NEIGHBOURS_NO2


def build_features(frame, cfg):
    df = frame.copy()
    for name in ["load", "wind", "solar"]:
        actual, forecast = f"{name}_actual_MW", f"{name}_forecast_MW"
        if actual in df and forecast in df:
            df[f"{name}_error_MW"] = df[actual] - df[forecast]
            df[f"abs_{name}_error_MW"] = df[f"{name}_error_MW"].abs()
    if {"load_actual_MW", "wind_actual_MW"} <= set(df):
        df["residual_load_onshore_MW"] = df.load_actual_MW - df.wind_actual_MW
    if {"load_error_MW", "wind_error_MW"} <= set(df):
        # Positiv verdi: høyere last / lavere landvind enn forventet.
        # Proxy, ikke målt ubalanse eller reserveaktivering.
        df["net_load_error_onshore_MW"] = df.load_error_MW - df.wind_error_MW
    net_columns = []
    for border in cfg["borders"]:
        export = f"flow_{cfg['area']}_{border}_MW"
        imports = f"flow_{border}_{cfg['area']}_MW"
        if {export, imports} <= set(df):
            name = f"net_import_{border}_MW"
            df[name] = df[imports] - df[export]
            net_columns.append(name)
        scheduled = f"scheduled_{cfg['area']}_{border}_MW"
        if {export, scheduled} <= set(df):
            df[f"flow_minus_schedule_{border}_MW"] = df[export] - df[scheduled]
        capacity = f"capacity_{cfg['area']}_{border}_MW"
        if {export, capacity} <= set(df):
            # Ikke en generell indikator for congestion i flow-based marked.
            df[f"export_to_published_capacity_ratio_{border}"] = df[export] / df[capacity].where(df[capacity] > 0)
    if net_columns:
        df["net_import_selected_borders_MW"] = df[net_columns].sum(axis=1, min_count=len(net_columns))
    if set(cfg["borders"]) == NEIGHBOURS_NO2 and len(net_columns) == len(NEIGHBOURS_NO2):
        df["net_import_MW"] = df[net_columns].sum(axis=1, min_count=len(net_columns))
    local = df.index.tz_convert(cfg["timezone"])
    df["hour_local"] = local.hour
    df["weekday_local"] = local.dayofweek
    df["month_local"] = local.month
    df["hour_sin"] = np.sin(2 * np.pi * local.hour / 24)
    df["hour_cos"] = np.cos(2 * np.pi * local.hour / 24)
    df["year_sin"] = np.sin(2 * np.pi * local.dayofyear / 365.25)
    df["year_cos"] = np.cos(2 * np.pi * local.dayofyear / 365.25)
    return df


def fit_thresholds(df, split):
    """Terskler læres kun i første del av tidsperioden."""
    names = ["load_forecast_MW", "wind_forecast_MW", "da_price_EUR_MWh",
             "abs_wind_error_MW", "abs_load_error_MW", "reservoir_deviation_z"]
    result = {}
    for name in names:
        if name in df:
            values = df.loc[df.index < split, name].dropna()
            if len(values) >= 24 and values.nunique() >= 3:
                low, high = values.quantile([1 / 3, 2 / 3])
                if low < high:
                    result[name] = [float(low), float(high)]
    return result


def apply_scenarios(df, thresholds):
    result = pd.DataFrame(index=df.index)
    for name, (low, high) in thresholds.items():
        if name not in df:
            continue
        labels = pd.Series(pd.NA, index=df.index, dtype="string")
        valid = df[name].notna()
        labels.loc[valid] = "middels"
        labels.loc[df[name] <= low] = "lav"
        labels.loc[df[name] >= high] = "høy"
        result[name] = labels
    if "net_import_selected_borders_MW" in df:
        s = df.net_import_selected_borders_MW
        result["flow_state"] = pd.Series(pd.NA, index=df.index, dtype="string")
        result.loc[s > 0, "flow_state"] = "import"
        result.loc[s < 0, "flow_state"] = "eksport"
        result.loc[s == 0, "flow_state"] = "null"
    required = {"load_forecast_MW", "wind_forecast_MW"}
    if required <= set(result):
        valid = result[list(required)].notna().all(axis=1)
        result["expected_state"] = pd.Series(pd.NA, index=df.index, dtype="string")
        result.loc[valid, "expected_state"] = "andre kombinasjoner"
        result.loc[valid & (result.load_forecast_MW == "høy") & (result.wind_forecast_MW == "lav"), "expected_state"] = "høy last / lav vind"
        result.loc[valid & (result.load_forecast_MW == "lav") & (result.wind_forecast_MW == "høy"), "expected_state"] = "lav last / høy vind"
    return result
