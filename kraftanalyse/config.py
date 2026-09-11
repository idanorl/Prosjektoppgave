"""Konfigurasjon og eksplisitt katalog over datavariabler."""
import ast
import json
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NEIGHBOURS_NO2 = {"DK_1", "NO_1", "NO_5", "DE_LU", "NL", "GB"}

# Vind = landbasert vind (B19), ikke summen av landbasert og havbasert vind.
CATALOG = {
    "load_actual": ("query_load", {}, "load_actual_MW", "MW", "actual"),
    "load_forecast": ("query_load_forecast", {}, "load_forecast_MW", "MW", "day_ahead"),
    "wind_actual": ("query_generation", {"psr_type": "B19"}, "wind_actual_MW", "MW", "actual"),
    "wind_forecast": ("query_wind_and_solar_forecast", {"psr_type": "B19"}, "wind_forecast_MW", "MW", "day_ahead"),
    "solar_actual": ("query_generation", {"psr_type": "B16"}, "solar_actual_MW", "MW", "actual"),
    "solar_forecast": ("query_wind_and_solar_forecast", {"psr_type": "B16"}, "solar_forecast_MW", "MW", "day_ahead"),
    "hydro_reservoir": ("query_generation", {"psr_type": "B12"}, "hydro_reservoir_generation_MW", "MW", "actual"),
    "hydro_river": ("query_generation", {"psr_type": "B11"}, "hydro_river_generation_MW", "MW", "actual"),
    "hydro_pumped": ("query_generation", {"psr_type": "B10"}, "hydro_pumped_generation_MW", "MW", "actual"),
    "nuclear": ("query_generation", {"psr_type": "B14"}, "nuclear_generation_MW", "MW", "actual"),
    "gas": ("query_generation", {"psr_type": "B04"}, "gas_generation_MW", "MW", "actual"),
    "da_price": ("query_day_ahead_prices", {}, "da_price_EUR_MWh", "EUR/MWh", "day_ahead"),
    "reservoir": ("query_aggregate_water_reservoirs_and_hydro_storage", {}, "reservoir_storage_MWh", "MWh", "weekly_actual"),
}


def load_config(path):
    cfg = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    cfg["start_ts"] = pd.Timestamp(cfg["start"], tz=cfg["timezone"]).tz_convert("UTC")
    cfg["end_ts"] = pd.Timestamp(cfg["end"], tz=cfg["timezone"]).tz_convert("UTC")
    if cfg["start_ts"] >= cfg["end_ts"]:
        raise ValueError("start må være før end (end er eksklusiv).")
    if not 1 <= cfg["chunk_days"] <= 14:
        raise ValueError("chunk_days må være 1–14.")
    if not 0.5 <= cfg["train_fraction"] <= 0.9:
        raise ValueError("train_fraction må være mellom 0.5 og 0.9.")
    if cfg["min_group_hours"] < 1:
        raise ValueError("min_group_hours må være positiv.")
    unknown = set(cfg["products"]) - set(CATALOG) - {"flow", "scheduled", "capacity"}
    if unknown:
        raise ValueError(f"Ukjente produkter: {unknown}")
    if cfg["area"] != "NO_2":
        raise ValueError("Denne piloten er validert for NO_2; endre katalog/geografikontroll før nye områder.")
    if not set(cfg["borders"]) <= NEIGHBOURS_NO2 or len(set(cfg["borders"])) != len(cfg["borders"]):
        raise ValueError("Ugyldig eller duplisert NO2-forbindelse.")
    cfg["run_name"] = f"{cfg['area']}_{cfg['start']}_{cfg['end']}"
    cfg["output"] = ROOT / "outputs" / cfg["run_name"]
    return cfg


def get_key():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    key = os.environ.get("ENTSOE_API_KEY")
    if key and key.strip():
        return key.strip()
    # Bakoverkompatibilitet: les en konstant, ikke kjør brukerens prisskript.
    source = ROOT / "Test_entsoe.py"
    if source.exists():
        tree = ast.parse(source.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "api_key" for t in node.targets):
                key = ast.literal_eval(node.value)
                if isinstance(key, str) and key:
                    return key
    raise ValueError("Sett miljøvariabelen ENTSOE_API_KEY.")


def specifications(cfg):
    specs = []
    for product in cfg["products"]:
        if product in CATALOG:
            method, kwargs, column, unit, basis = CATALOG[product]
            specs.append(dict(product=product, method=method, args=[cfg["area"]],
                              kwargs=kwargs, column=column, unit=unit, basis=basis))
        else:
            method = {"flow": "query_crossborder_flows", "scheduled": "query_scheduled_exchanges",
                      "capacity": "query_net_transfer_capacity_dayahead"}[product]
            for border in cfg["borders"]:
                for origin, destination in [(cfg["area"], border), (border, cfg["area"])]:
                    column = f"{product}_{origin}_{destination}_MW"
                    specs.append(dict(product=product, method=method, args=[origin, destination],
                                      kwargs={"dayahead": True} if product == "scheduled" else {},
                                      column=column, unit="MW", basis="actual" if product == "flow" else "day_ahead"))
    return specs
