"""Sammenstill last og reservekapasitet i NO2, 2024–2025, uten gapfylling.

Kjør via analyse_2025.py hourly. Den tidligere ukesanalysen endres ikke.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json

import numpy as np
import pandas as pd
from openpyxl import load_workbook

from .config import ROOT, CATALOG
from .fetch import fetch_one, json_write
from .intervals import aggregate
from .reserve_capacity import download_capacity, validate_capacity

PROCESSED = ROOT / "Data" / "processed" / "hourly_2024_2025"
INTERIM = ROOT / "Data" / "interim" / "hourly_2024_2025"
OUTPUT = ROOT / "outputs" / "hourly_2024_2025"
TZ = "Europe/Oslo"
PRODUCTS = {
    "mfrr_up": "mFRR CM Up", "mfrr_down": "mFRR CM Down",
    "afrr_up": "aFRR CM Up", "afrr_down": "aFRR CM Down",
    "fcr_n_d1": "FCR-N D−1", "fcr_n_d2": "FCR-N D−2",
}


def configuration():
    cfg = json.loads((ROOT / "configs" / "hourly_2024_2025.json").read_text(encoding="utf-8"))
    if (cfg["start"], cfg["end"], cfg["timezone"]) != ("2024-01-01", "2026-01-01", TZ):
        raise ValueError("Denne arbeidsflyten er avgrenset til 2024–2025, Europe/Oslo, og de lokale årsfilene.")
    cfg.update(start_ts=pd.Timestamp(cfg["start"], tz=TZ).tz_convert("UTC"),
               end_ts=pd.Timestamp(cfg["end"], tz=TZ).tz_convert("UTC"),
               raw_root=ROOT / "Data" / "raw" / "entsoe_hourly_2024_2025", allow_legacy=False)
    if not 1 <= cfg["chunk_days"] <= 14 or not 0 <= cfg["producer_share"] <= 1:
        raise ValueError("Ugyldig bolkstørrelse eller produsentandel.")
    if not 0 < cfg["monthly_min_coverage"] <= 1:
        raise ValueError("Dekningskravet må være større enn 0 og høyst 1.")
    return cfg


def download_inputs(cfg, offline):
    """To samtidige forespørsler; egne råuttak, ingen gamle råfiler overskrives."""
    specs = []
    for area, suffix, domain in [("NO_2", "no2", "10YNO-2--------T"), ("NO", "no", "10YNO-0--------C")]:
        for product in ["load_actual", "load_forecast"] + (["da_price"] if area == "NO_2" else []):
            method, kwargs, _, unit, basis = CATALOG[product]
            column = f"{product}_{suffix}_{'eur_mwh' if product == 'da_price' else 'mw'}"
            spec = dict(product=product, method=method, args=[area], kwargs=kwargs,
                        column=column, unit=unit, basis=basis, expected_domain=domain)
            specs.append((dict(cfg, area=area), spec))
    manifests, loads, capacities = [], {}, {}
    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs = [("load", executor.submit(fetch_one, c, s, offline)) for c, s in specs]
        jobs += [(family, executor.submit(download_capacity, cfg, family, offline))
                 for family in ["mfrr", "afrr", "fcr"]]
        for name, job in jobs:
            result = job.result()
            if name == "load":
                spec, intervals, records = result
                intervals.to_csv(INTERIM / f"{spec['column']}_intervals.csv", index=False)
                loads[spec["column"]] = aggregate(intervals, cfg["start_ts"], cfg["end_ts"])
            else:
                frame, records = result
                frame.to_csv(INTERIM / f"entsoe_capacity_{name}.csv", index=False)
                capacities[name] = frame
            manifests.extend(records)
            json_write(OUTPUT / "tables" / "download_manifest.json", manifests)
    return loads, capacities, manifests


def read_statnett(path, first_column):
    """Finn eksportens tabell under metadata, og behold de opprinnelige enhetene."""
    if path.suffix == ".csv":
        frame = pd.read_csv(path, comment="#")
    else:
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = iter(book["Data"].iter_rows(values_only=True))
            header = next(row for row in rows if row and row[0] == first_column)
            width = len(header)
            frame = pd.DataFrame([row[:width] for row in rows if row and row[0] is not None], columns=header)
        finally:
            book.close()
    return frame


def number(values):
    return pd.to_numeric(values.astype("string").str.replace(",", ".", regex=False).replace("", pd.NA), errors="raise").astype(float)


def timestamps(values):
    return pd.to_datetime(values, format="%d.%m.%Y %H:%M:%S %z", utc=True)


def local_inputs(index):
    """Hold FCR-auksjoner atskilt. FCR-D uten retningsmerking er kun kontrollfil."""
    folder = ROOT / "Data" / "raw" / "statnett"
    collected, national, fcr_d, inventory = {}, [], [], []

    def record(path, frame, product, geography, unit, duplicate_key):
        inventory.append(dict(file=str(path.relative_to(ROOT)), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                              source="Statnett", product=product, geography=geography,
                              first_utc=frame.time_utc.min(), last_utc=frame.time_utc.max(),
                              rows=len(frame), duplicate_keys=int(frame.duplicated(duplicate_key).sum()),
                              missing_values=frame.isna().sum().to_dict(), original_resolution="1h",
                              units=unit, timezone="Explicit UTC offset in local timestamps"))
    for year in [2024, 2025]:
        for family, filelabel in [("mfrr", "mFRR"), ("afrr", "aFRR")]:
            suffix = ".csv" if (family, year) == ("mfrr", 2025) else ".xlsx"
            path = folder / f"OtherReserves-{filelabel}-CM-{year}{suffix}"
            data = read_statnett(path, "Datetime Start")
            data = data.loc[data["Elspot Area"].eq("NO2")].copy()
            start, end = timestamps(data["Datetime Start"]), timestamps(data["Datetime End"])
            if not (end-start).eq(pd.Timedelta(hours=1)).all():
                raise ValueError(f"Uventet Statnett-oppløsning: {path.name}")
            frame = pd.DataFrame(dict(time_utc=start, direction=data.Direction.str.lower(),
                                      price_eur_mw=number(data["Price (EUR/MW)"]), volume_mw=number(data["Volume (MW)"])))
            if not set(frame.direction) <= {"up", "down"}:
                raise ValueError("Ukjent Statnett-retning.")
            record(path, frame, f"{filelabel} CM", "NO2", "EUR/MW per delivery hour; MW", ["time_utc", "direction"])
            frame = validate_capacity(frame)
            for direction, part in frame.groupby("direction"):
                collected.setdefault(f"{family}_{direction}", []).append(part.set_index("time_utc")[["price_eur_mw", "volume_mw"]])
        for auction in [1, 2]:
            path = folder / f"PrimaryReservesD-{auction}-{year}.xlsx"
            data = read_statnett(path, "Time(Local)")
            data = data.loc[data.Area.eq("NO2")].copy()
            frame = pd.DataFrame(dict(time_utc=timestamps(data["Time(Local)"]), direction="symmetric",
                                      price_eur_mw=number(data["FCR-N Price EUR/MW"]), volume_mw=number(data["FCR-N Volume MW"])))
            record(path, frame, f"FCR-N D-{auction}", "NO2", "EUR/MW per delivery hour; MW", ["time_utc"])
            frame = validate_capacity(frame)
            collected.setdefault(f"fcr_n_d{auction}", []).append(frame.set_index("time_utc")[["price_eur_mw", "volume_mw"]])
            fcr_d.append(pd.DataFrame(dict(time_utc=timestamps(data["Time(Local)"]), auction=f"D-{auction}",
                                          price_eur_mw=number(data["FCR-D Price EUR/MW"]), volume_mw=number(data["FCR-D Volume MW"]))))
        path = folder / f"ProductionConsumption-{year}.xlsx"
        data = read_statnett(path, "Time(Local)")
        national.append(pd.DataFrame(dict(time_utc=timestamps(data["Time(Local)"]),
                                          reported_production=number(data.Production),
                                          reported_consumption=number(data.Consumption))))
        record(path, national[-1], "Production / consumption", "Norway", "Export has no unit; portal hourly MWh; timestamp convention unverified", ["time_utc"])
        # Begge årsuttak har en ekstra time fra foregående år. Velg bare det
        # navngitte kalenderåret, ikke en vilkårlig revisjon av grensetimen.
        own_year = national[-1].time_utc.dt.tz_convert(TZ).dt.year.eq(year)
        inventory[-1]["outside_named_year_rows"] = int((~own_year).sum())
        national[-1] = national[-1].loc[own_year]
    local = {}
    for product, parts in collected.items():
        frame = pd.concat(parts).sort_index()
        if frame.index.duplicated().any():
            raise ValueError(f"Duplisert Statnett-time i {product}.")
        local[product] = frame.reindex(index)
    pd.concat(fcr_d).to_csv(INTERIM / "statnett_fcr_d_unconfirmed_direction.csv", index=False)
    # Overlappende eksportår kan ha samme grensetime. Motstridende verdier avvises.
    national = pd.concat(national).drop_duplicates().set_index("time_utc").sort_index()
    if national.index.duplicated().any():
        raise ValueError("Motstridende nasjonale Statnett-verdier.")
    national.reindex(index).to_csv(INTERIM / "statnett_national_reported_hourly.csv")
    json_write(OUTPUT / "tables" / "statnett_source_inventory.json", inventory)
    return local, national.reindex(index)


def comparison(left, right, series, year):
    pair = pd.concat([left.rename("entsoe"), right.rename("statnett")], axis=1)
    pair = pair.loc[pair.index.tz_convert(TZ).year == year].dropna()
    diff = pair.entsoe-pair.statnett
    return dict(series=series, year=year, overlap_hours=len(pair),
                mean_absolute_difference=diff.abs().mean(), max_absolute_difference=diff.abs().max(),
                differing_hours=int((diff.abs() > 0.011).sum()))


def build_table(cfg, loads, capacities):
    index = pd.date_range(cfg["start_ts"], cfg["end_ts"], freq="h", inclusive="left", name="time_utc")
    table = pd.DataFrame(loads, index=index)
    local, national = local_inputs(index)
    metadata, checks = {}, []
    for product, label in PRODUCTS.items():
        source = "Statnett"
        data = local[product]
        if not product.startswith("fcr"):
            family, direction = product.split("_")
            api = capacities[family]
            api = api.loc[api.direction.eq(direction)].set_index("time_utc")[["price_eur_mw", "volume_mw"]].reindex(index)
            if api.notna().any().any():
                data, source = api, "ENTSO-E"
            for field in ["price_eur_mw", "volume_mw"]:
                checks.extend(comparison(api[field], local[product][field], f"{product}_{field}", year) for year in [2024, 2025])
        for field in ["price_eur_mw", "volume_mw"]:
            column = f"{product}_{field}"
            table[column] = data[field]
            metadata[column] = dict(source=source, area="NO2", product=label, native_resolution="PT60M",
                                    unit="EUR/MW per delivery hour" if field.startswith("price") else "MW",
                                    fallback="whole series only; no gap filling")
    # Nasjonal eksport kontrolleres uten automatisk tidsforskyvning eller innfylling.
    checks.extend(comparison(table.load_actual_no_mw, national.reported_consumption,
                             "national_load_reported_timestamp_unverified", year) for year in [2024, 2025])
    for area in ["no2", "no"]:
        error = table[f"load_actual_{area}_mw"]-table[f"load_forecast_{area}_mw"]
        table[f"load_error_{area}_mw"] = error
        table[f"load_abs_error_{area}_mw"] = error.abs()
    table.insert(0, "time_local", index.tz_convert(TZ).astype(str))
    for name, values in [("year", index.tz_convert(TZ).year), ("month", index.tz_convert(TZ).month),
                         ("day", index.tz_convert(TZ).day), ("hour", index.tz_convert(TZ).hour)]:
        table[name] = values
    for column in loads:
        resolutions = pd.read_csv(INTERIM / f"{column}_intervals.csv", usecols=["resolution_s"])
        metadata[column] = dict(source="ENTSO-E", area="NO2" if "no2" in column else "Norway",
                                unit="EUR/MWh" if "price" in column else "MW",
                                native_resolution_seconds=sorted(resolutions.resolution_s.unique().tolist()),
                                aggregation="duration-weighted hourly mean, 100% within-hour coverage",
                                forecast_vintage="historical API snapshot; initial auction-time vintage not certified")
    for area in ["no", "no2"]:
        for kind in ["error", "abs_error"]:
            metadata[f"load_{kind}_{area}_mw"] = dict(source="Derived from ENTSO-E", area=area.upper(), unit="MW",
                                                      aggregation="actual minus forecast, absolute value for abs_error; paired hours only")
    table.to_csv(PROCESSED / "combined_hourly_2024_2025.csv")
    json_write(OUTPUT / "tables" / "column_sources.json", metadata)
    pd.DataFrame(checks).to_csv(OUTPUT / "tables" / "source_comparison.csv", index=False)
    quality = []
    for year in [2024, 2025]:
        subset = table.loc[index.tz_convert(TZ).year == year]
        for column in [c for c in subset.select_dtypes("number") if c not in {"year", "month", "day", "hour"}]:
            series = subset[column].dropna()
            quality.append(dict(year=year, column=column, source=metadata[column]["source"], unit=metadata[column]["unit"],
                                analysis_resolution="1h", expected_hours=len(subset), valid_hours=len(series),
                                missing_hours=len(subset)-len(series), coverage=len(series)/len(subset),
                                first_valid=series.index.min(), last_valid=series.index.max()))
    pd.DataFrame(quality).to_csv(OUTPUT / "tables" / "hourly_coverage.csv", index=False)
    return table


def run(offline=False, download_only=False, build_only=False, producer_share=None):
    cfg = configuration()
    if producer_share is not None:
        if not np.isfinite(producer_share) or not 0 <= producer_share <= 1:
            raise ValueError("Produsentandelen må være mellom 0 og 1.")
        cfg["producer_share"] = producer_share
    for path in [PROCESSED, INTERIM, OUTPUT / "tables", OUTPUT / "figures"]:
        path.mkdir(parents=True, exist_ok=True)
    loads, capacities, manifests = download_inputs(cfg, offline)
    failed = [r for r in manifests if r.get("status") in {"not_cached", "validation_error", "network_error", "http_error", "request_error"}]
    print(f"Uttak ferdig: {len(manifests)} bolker; {len(failed)} med manglende cache/feil.", flush=True)
    exclusions = [r for r in manifests if r.get("status") == "conflicting_observations_excluded"]
    if exclusions:
        print(f"Merk: motstridende observasjoner i {len(exclusions)} bolk(er) er utelatt; se download_manifest.json.", flush=True)
    if download_only:
        return 2 if failed else 0
    table = build_table(cfg, loads, capacities)
    if not build_only:
        from .hourly_plots import make_figures
        make_figures(table, cfg)
    print(f"Timetabell: {PROCESSED / 'combined_hourly_2024_2025.csv'}", flush=True)
    print(f"Resultater: {OUTPUT}", flush=True)
    return 2 if failed else 0


def national_mfrr_2025():
    """Statnett: observerte nasjonale månedsbeløp, uten utfylling av mangler."""
    from .hourly_plots import national_mfrr_figure
    path = ROOT / "Data/raw/statnett/OtherReserves-mFRR-CM-2025.csv"
    raw = read_statnett(path, "Datetime Start")
    frame = pd.DataFrame({"start": timestamps(raw["Datetime Start"]),
                          "end": timestamps(raw["Datetime End"]),
                          "area": raw["Elspot Area"], "direction": raw.Direction,
                          "price_eur_mw": number(raw["Price (EUR/MW)"]),
                          "volume_mw": number(raw["Volume (MW)"])})
    frame["duration_hours"] = (frame.end-frame.start).dt.total_seconds()/3600
    if not frame.duration_hours.eq(1).all():
        raise ValueError("Pris per leveransetime: andre varigheter krever ny enhetskontroll.")
    if not set(frame.area) <= {"NO1", "NO2", "NO3", "NO4", "NO5"} or not set(frame.direction) <= {"Up", "Down"}:
        raise ValueError("Ukjent område eller retning.")
    if frame.duplicated(["area", "direction", "start"]).any():
        raise ValueError("Dupliserte leveringsperioder; stopp før summering.")
    if frame.volume_mw.lt(0).any() or frame[["price_eur_mw", "volume_mw"]].isin([np.inf, -np.inf]).any().any():
        raise ValueError("Ugyldig volum eller pris.")
    start, end = pd.Timestamp("2025-01-01", tz=TZ), pd.Timestamp("2026-01-01", tz=TZ)
    expected = pd.date_range(start, end, freq="h", inclusive="left").tz_convert("UTC")
    if not frame.start.isin(expected).all():
        raise ValueError("Levering utenfor kalenderåret eller timegitteret.")
    frame["month"] = frame.start.dt.tz_convert(TZ).dt.month
    frame["procurement_value_eur"] = frame.price_eur_mw * frame.volume_mw * frame.duration_hours
    coverage, missing = [], []
    for area in ["NO1", "NO2", "NO3", "NO4", "NO5"]:
        for direction in ["Up", "Down"]:
            part = frame.loc[frame.area.eq(area) & frame.direction.eq(direction)]
            valid = part.dropna(subset=["price_eur_mw", "volume_mw"])
            for timestamp in expected.difference(valid.start):
                missing.append(dict(area=area, direction=direction, time_utc=timestamp,
                                    time_local=timestamp.tz_convert(TZ)))
            for month in range(1, 13):
                n_expected = int((expected.tz_convert(TZ).month == month).sum())
                observed = part.loc[part.month.eq(month)]
                n_valid = int(valid.month.eq(month).sum())
                coverage.append(dict(area=area, direction=direction, month=month,
                    expected_periods=n_expected, observed_periods=len(observed), valid_periods=n_valid,
                    missing_periods=n_expected-n_valid, coverage=n_valid/n_expected))
    quality = pd.DataFrame(coverage)
    monthly = frame.groupby(["month", "direction"]).procurement_value_eur.sum(min_count=1).reindex(
        pd.MultiIndex.from_product([range(1, 13), ["Up", "Down"]], names=["month", "direction"])).reset_index()
    counts = quality.groupby(["month", "direction"])[["expected_periods", "valid_periods", "missing_periods"]].sum().reset_index()
    monthly = monthly.merge(counts, on=["month", "direction"])
    monthly["coverage"] = monthly.valid_periods/monthly.expected_periods
    monthly["procurement_value_million_eur"] = monthly.procurement_value_eur/1e6
    tables = OUTPUT / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    prefix = "statnett_national_mfrr_2025"
    monthly.to_csv(tables / f"{prefix}_monthly.csv", index=False)
    quality.to_csv(tables / f"{prefix}_coverage.csv", index=False)
    pd.DataFrame(missing, columns=["area", "direction", "time_utc", "time_local"]).to_csv(tables / f"{prefix}_missing.csv", index=False)
    frame.to_csv(tables / f"{prefix}_observations.csv", index=False)
    annual = frame.groupby("direction").procurement_value_eur.sum(min_count=1)
    report = dict(source=str(path.relative_to(ROOT)), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        rows=len(frame), missing_cells=raw.isna().sum().to_dict(), duplicate_keys=0,
        annual_observed_value_eur=annual.to_dict(), annual_total_eur=annual.sum(min_count=1),
        missing_periods=len(missing), formula="Hourly delivery price EUR/MW * MW * duration_hours (all durations = 1)")
    json_write(tables / f"{prefix}_qa.json", report)
    print("Annual observed EUR:", annual.to_dict(), "Total:", annual.sum(min_count=1))
    print("Observations by area/direction:\n", frame.groupby(["area", "direction"]).size().to_string())
    print("Monthly coverage and observed values:\n", monthly.to_string(index=False))
    print("Missing periods (not filled):\n", pd.DataFrame(missing).to_string(index=False))
    national_mfrr_figure(monthly)
