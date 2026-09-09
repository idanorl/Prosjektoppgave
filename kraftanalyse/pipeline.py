"""Én inngang fra rådata til tabeller, figurer og lesbar rapport."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path

import pandas as pd

from .analysis import baseline_models, conditional_summary, model_scenario_summary
from .config import ROOT, load_config
from .external import read_reserve, read_reservoir
from .features import apply_scenarios, fit_thresholds
from .fetch import fetch_all, json_write
from .plots import conditional_plot, forecast_plot, quality_plot, reserve_plot, system_plot
from .process import build_master, forecast_metrics, quality_tables


def run(cfg, offline=False, freq="1h", reserve=None, reservoir=None, model=None):
    # Separate analysemapper hindrer at et kvartersløp overskriver timeresultatet.
    cfg = cfg.copy()
    suffix = f"_{freq}"
    external_hashes = {}
    for label, path in [("reserve", reserve), ("reservoir", reservoir), ("model", model)]:
        if path:
            digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            external_hashes[label] = digest
            suffix += f"_{label}_{digest[:8]}"
    cfg["run_name"] += suffix
    cfg["output"] = ROOT / "outputs" / cfg["run_name"]
    figures, tables = cfg["output"] / "figures", cfg["output"] / "tables"
    figures.mkdir(parents=True, exist_ok=True)
    tables.mkdir(parents=True, exist_ok=True)
    results = fetch_all(cfg, offline=offline)
    df, catalog = build_master(results, cfg, freq)
    if reservoir:
        hydro, normal = read_reservoir(reservoir, cfg, df.index)
        df = df.join(hydro)
        normal.to_csv(tables / "reservoir_weekly_normal.csv")
    info = None
    if reserve:
        target, info = read_reserve(reserve, cfg, freq)
        df = df.join(target)
        json_write(tables / "reserve_product.json", info)
    split = df.index[int(len(df) * cfg["train_fraction"])]
    thresholds = fit_thresholds(df, split)
    scenarios = apply_scenarios(df, thresholds)
    target = "reserve_target" if reserve else "da_price_EUR_MWh"
    label = f"{info['product']} {info['stage']} {info['metric']} ({info['unit']})" if info else "Døgnmarkedspris (EUR/MWh)"
    summary = (conditional_summary(df, scenarios, target, split, cfg["min_group_hours"], freq)
               if target in df else pd.DataFrame())
    quality, monthly = quality_tables(df, cfg, freq)
    metrics = forecast_metrics(df)
    processed = ROOT / "Data" / "processed" / cfg["run_name"]
    processed.mkdir(parents=True, exist_ok=True)
    df.assign(area=cfg["area"]).to_csv(processed / "system_state.csv")
    scenarios.to_csv(processed / "scenarios.csv")
    quality.to_csv(tables / "coverage.csv", index=False)
    monthly.to_csv(tables / "coverage_monthly.csv")
    metrics.to_csv(tables / "forecast_metrics.csv", index=False)
    catalog.to_csv(tables / "data_catalog.csv", index=False)
    summary.to_csv(tables / "conditional_distributions.csv", index=False)
    json_write(tables / "scenario_thresholds.json", {"training_before_utc": split.isoformat(), "thresholds": thresholds})
    json_write(tables / "run_config.json", {**cfg, "freq": freq, "reserve_file": reserve,
               "reservoir_file": reservoir, "model_file": model, "external_sha256": external_hashes,
               "versions": {p: version(p) for p in ["entsoe-py", "pandas", "numpy", "matplotlib"]}})
    quality_plot(monthly, catalog, cfg, figures)
    for variable in ["load", "wind", "solar"]:
        forecast_plot(df, variable, cfg, figures)
    system_plot(df, cfg, figures)
    conditional_plot(summary, label, figures)
    model_metrics, predictions, coefficients, baseline_note = baseline_models(df, split)
    if not model_metrics.empty:
        model_metrics.to_csv(tables / "baseline_metrics.csv", index=False)
        predictions.to_csv(tables / "baseline_predictions.csv")
        coefficients.to_csv(tables / "baseline_coefficients.csv", index=False)
        reserve_plot(model_metrics, predictions, info, figures)
    if model:
        if freq != "1h":
            raise ValueError("Modellscenarioimport støttes foreløpig kun for timeanalysen.")
        model_scenario_summary(model, cfg, thresholds).to_csv(tables / "model_scenario_comparison.csv", index=False)
    manifest = [r for _, _, records in results for r in records]
    problems = [r for r in manifest if r.get("status") not in {"legacy_csv", "downloaded"}]
    lines = ["# NO2 – systemtilstand og scenarioanalyse", "",
             f"Periode: {cfg['start']} til {cfg['end']} (sluttdato eksklusiv). Oppløsning: {freq}.",
             f"Scenario-/treningsperiode slutter {split.tz_convert(cfg['timezone'])}. Senere observasjoner brukes i sammenligningene.",
             "", "## Start med figurene", "",
             "- [Datakvalitet](figures/00_data_quality.png)",
             "- [Last og prognosefeil](figures/01_load.png)",
             "- [Landbasert vind og prognosefeil](figures/01_wind.png)",
             "- [Systemtilstand og fysisk flyt](figures/02_system_state.png)",
             "- [Betingede fordelinger](figures/03_conditional_distributions.png)", "",
             "## Datagrunnlag", "", "| Variabel | Tilgjengelig | Mangler |", "|---|---:|---:|"]
    for row in quality.itertuples():
        if row.variable in set(catalog.variable):
            lines.append(f"| {row.variable} | {row.available}/{row.expected} | {row.missing_pct:.2f} % |")
    lines += ["", "## Prognosefeil", "", "Alle feil er faktisk minus prognose. Vind gjelder B19 (landbasert vind).", ""]
    for row in metrics.itertuples():
        lines.append(f"- {row.variable}: MAE {row.MAE_MW:.1f} MW, WAPE {row.WAPE_pct:.2f} %, bias {row.bias_actual_minus_forecast_MW:+.1f} MW; n={row.n}.")
    if not summary.empty:
        lines += ["", "## Dekning av scenarioer i testperioden", ""]
        for variable, groups in summary.groupby("scenario_variable"):
            usable = groups.loc[groups.sufficient]
            if len(usable) < 2:
                lines.append(f"- `{variable}`: færre enn to grupper med tilstrekkelig data. Ingen meningsfull høy/lav-sammenligning i denne testperioden.")
        lines.append("En ettårsserie kan gi vinterdominert trening og sommerdominert test. For mer robuste sesongsammenligninger: utvid perioden og bruk flere kronologiske testvinduer.")
    lines += ["", "## Tolkning og avgrensning", "",
              f"- Fordelingene gjelder **{label}**.",
              "- Punkt og intervall viser median og 10.–90. persentil, ikke usikkerheten til estimert median.",
              "- Gruppeforskjeller kan skyldes sesong, klokkeslett og andre forhold; de dokumenterer ikke årsak.",
              "- Nettoimport gjelder bare valgte forbindelser. Full NO2-nettoimport krever alle seks forbindelser.",
              "- Net-load-feil bruker last og landvind; den er en proxy og ikke faktisk systemubalanse.",
              "- Historiske actual-/forecast-data kan være revidert; publiseringsvintager ved markedsbeslutningen er ikke sikret.",
              "- Samlet MW-effekt aggregeres med tidsvekting. MWh-aktivering summeres. Manglende data blir ikke null.",
              f"- {baseline_note}",
              "- Reserve-/magasinimport er testet med syntetiske testdata, men må også kildevalideres med ditt faktiske produkt.", ""]
    if not reserve:
        lines += ["**Ingen reservepriser er importert.** Døgnmarkedspris brukes til å demonstrere scenarioarbeidsflyten. Dette er ikke evidens om reservepriser.", ""]
    if not reservoir:
        lines += ["**Magasinfylling mangler.** Sesongjusterte magasinscenarioer krever en validert prosentserie og minst tre tidligere år per ISO-uke. ENTSO-E lagret energi (MWh) er et separat produkt.", ""]
    if problems:
        counts = pd.Series([r["status"] for r in problems]).value_counts()
        lines += ["## Dataproblemer", "", *(f"- {name}: {count} forespørselsbolker." for name, count in counts.items()),
                  "Se `tables/download_manifest.json` for variabel, periode og feiltype. Resultatene er delvise.", ""]
    incomplete = quality.loc[(quality.variable.isin(catalog.variable)) & (quality.missing_pct > 0)]
    if not incomplete.empty:
        lines += ["## Hull i mottatte tidsserier", ""]
        for row in incomplete.itertuples():
            lines.append(f"- `{row.variable}`: {row.expected-row.available} manglende analyseintervaller; lengste hull {row.longest_gap_hours:g} timer.")
    lines += ["## Kilder og metode", "",
              "- [ENTSO-E Manual of Procedures](https://www.entsoe.eu/data/transparency-platform/mop/)",
              "- [entsoe-py](https://github.com/EnergieID/entsoe-py)",
              "- Se `docs/METODE.md` i prosjektroten for fortegn, temporal aggregering og modellbegrensninger."]
    (cfg["output"] / "rapport.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Ferdig: {cfg['output'] / 'rapport.md'}", flush=True)
    print(f"Felles datasett: {processed / 'system_state.csv'}", flush=True)
    print(f"Dataproblemer: {len(problems)} forespørselsbolker. Se rapporten.", flush=True)
    return df, cfg["output"]


def main():
    parser = argparse.ArgumentParser(description="NO2: reproduserbart systemtilstandsdatasett og scenarioanalyser.")
    parser.add_argument("--config", default=str(ROOT / "configs" / "no2.json"))
    parser.add_argument("--offline", action="store_true", help="Bruk bare lagrede uttak")
    parser.add_argument("--freq", choices=["1h", "15min"], default="1h")
    parser.add_argument("--reserve", help="CSV: ett spesifisert reserveprodukt")
    parser.add_argument("--reservoir", help="CSV: ukentlig magasinfylling med publiseringstid")
    parser.add_argument("--model", help="CSV: modellscenarioer, holdes atskilt fra historikken")
    args = parser.parse_args()
    cfg = load_config(args.config)
    run(cfg, args.offline, args.freq, args.reserve, args.reservoir, args.model)
