"""Validerte CSV-innganger for reserveprodukt og ukentlig magasinfylling."""
from pathlib import Path

import numpy as np
import pandas as pd

from .intervals import aggregate, clean_intervals


def aware_dates(series):
    # Ikke tolk naive lokale klokkeslett som UTC ved et uhell.
    if any(pd.Timestamp(value).tzinfo is None for value in series):
        raise ValueError("Alle tidsstempler må ha Z eller eksplisitt UTC-offset.")
    return pd.to_datetime(series, utc=True, format="mixed")


def read_reserve(path, cfg, freq):
    df = pd.read_csv(path)
    required = {"start", "end", "area", "product", "direction", "stage", "metric", "unit", "value", "source"}
    if not required <= set(df) or df.empty or df[list(required)].isna().any().any():
        raise ValueError("Reservefilen mangler rader eller obligatoriske felt; se templates/reserve.csv.")
    identity = ["area", "product", "direction", "stage", "metric", "unit", "source"]
    if any(df[c].nunique() != 1 for c in identity):
        raise ValueError("Én reservefil skal beskrive ett produkt, én retning, ett marked, én måleenhet og én kilde.")
    info = df.iloc[0][identity].to_dict()
    if info["area"] != cfg["area"]:
        raise ValueError("Reserveområdets geografi matcher ikke systemdataene.")
    if info["product"] not in {"FCR-N", "FCR-D", "aFRR", "mFRR", "mFRR-D"}:
        raise ValueError("Ukjent reserveprodukt; ikke bruk ubalansepris som reservepris.")
    if info["stage"] not in {"capacity", "activation"} or info["direction"] not in {"up", "down", "symmetric"}:
        raise ValueError("Ugyldig reservemarked eller retning.")
    units = {("capacity", "price"): {"EUR/MW/h", "NOK/MW/h"},
             ("capacity", "volume"): {"MW"},
             ("activation", "price"): {"EUR/MWh", "NOK/MWh"},
             ("activation", "energy"): {"MWh"}}
    if info["unit"] not in units.get((info["stage"], info["metric"]), set()):
        raise ValueError("Enheten matcher ikke reservemarkedet og målet; ingen automatisk valuta-/energikonvertering.")
    for c in ["start", "end"]:
        df[c] = aware_dates(df[c])
    frame = clean_intervals(df[["start", "end", "value"]])
    # Kapasitetspriser er uttrykkelig oppgitt per MW per time og gjelder leveranseblokken.
    # Aktiveringsenergi fordeles ikke fra grovere blokker til finere oppløsning.
    if info["stage"] == "capacity":
        frame["resolution_s"] = pd.Timedelta(freq).total_seconds()
    result = aggregate(frame, cfg["start_ts"], cfg["end_ts"], freq,
                       kind="sum" if info["metric"] == "energy" else "mean")
    info["path"] = str(Path(path).resolve())
    return result.rename("reserve_target"), info


def read_reservoir(path, cfg, index):
    df = pd.read_csv(path)
    required = {"observed_at", "available_at", "area", "filling_pct", "source"}
    if not required <= set(df) or df.empty or df[list(required)].isna().any().any():
        raise ValueError("Magasinfilen må følge templates/reservoir.csv.")
    if set(df.area) != {cfg["area"]} or df.source.nunique() != 1:
        raise ValueError("Magasindata må ha samme område som analysen og én konsistent kilde.")
    for c in ["observed_at", "available_at"]:
        df[c] = aware_dates(df[c])
    if (df.available_at < df.observed_at).any() or df.observed_at.duplicated().any():
        raise ValueError("Ugyldig publiseringstid eller dupliserte magasinobservasjoner.")
    df["filling_pct"] = pd.to_numeric(df.filling_pct, errors="raise")
    if not df.filling_pct.between(0, 100).all():
        raise ValueError("Magasinfylling må være prosent mellom 0 og 100.")
    local = df.observed_at.dt.tz_convert(cfg["timezone"])
    df["week"] = local.dt.isocalendar().week.to_numpy()
    df["year"] = local.dt.isocalendar().year.to_numpy()
    if df.duplicated(["year", "week"]).any():
        raise ValueError("Forventet én magasinobservasjon per ISO-uke.")
    # Normal beregnes kun fra historikk kjent før analyseperiodens start.
    baseline = df.loc[(df.observed_at < cfg["start_ts"]) & (df.available_at < cfg["start_ts"])]
    normal = baseline.groupby("week").filling_pct.agg(["mean", "std", "count"])
    normal.loc[(normal["count"] < 3) | (normal["std"] <= 0), ["mean", "std"]] = np.nan
    df["reservoir_deviation_z"] = (df.filling_pct - df.week.map(normal["mean"])) / df.week.map(normal["std"])
    df = df.sort_values(["available_at", "observed_at"]).drop_duplicates("available_at", keep="last")
    joined = pd.merge_asof(pd.DataFrame({"timestamp": index}),
                           df[["available_at", "observed_at", "filling_pct", "reservoir_deviation_z"]],
                           left_on="timestamp", right_on="available_at", direction="backward",
                           tolerance=pd.Timedelta(days=7)).set_index("timestamp")
    # En forsinket publisering gjør ikke en gammel observasjon fersk.
    old = joined.index.to_series() - joined.observed_at > pd.Timedelta(days=14)
    joined.loc[old, ["filling_pct", "reservoir_deviation_z"]] = np.nan
    joined = joined.rename(columns={"filling_pct": "reservoir_filling_pct"})
    return joined[["reservoir_filling_pct", "reservoir_deviation_z"]], normal
