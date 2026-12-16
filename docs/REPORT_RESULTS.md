# Reproducing the report results

The references below use the numbering in the local report PDF
`Prosjektoppgave_Norland_2026 (21).pdf`. Run the commands from the repository
root in PowerShell after installing the [pinned dependencies](../requirements-analysis.txt).
Use a separate working copy with the local inputs. Several commands replace
exports with the same filename.

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:MPLBACKEND = "Agg"
& $py -B -m unittest discover -s tests
```

## Data availability

The table distinguishes files present in the locally recorded GitHub
`origin/main` (`babc2a0`) from files available in the project workspace only.
The GitHub endpoint could not be reached during the check.

| Input | Availability |
| --- | --- |
| Earlier NO2 ENTSO-E extracts, intermediate load data and processed system-state data | GitHub includes older extracts under `Data/raw/entsoe/NO_2/`. The report workflow reuses `Data/interim/NO_2_2025-09-06_2026-09-06_1h/load_actual_MW.csv` and `Data/processed/NO_2_2025-09-06_2026-09-06_1h/system_state.csv`, both tracked. |
| NO2 hourly data for 2024–2025 | Local. Keep `Data/raw/entsoe_hourly_2024_2025/`, the source workbooks in `Data/raw/statnett/`, `Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv` and `outputs/hourly_2024_2025/tables/column_sources.json`. |
| NO2 hourly snapshot for 2026 | Local. Keep `Data/raw/entsoe_hourly_2026/20261015T104603847132Z/` and both `combined_hourly_2026.csv` and `combined_hourly_2026_reconciled.csv` under `Data/processed/hourly_2026/20261015T104603847132Z/`. Reconciliation uses `Data/raw/statnett/OtherReserves-aFRR-CM-2026.xlsx` and the snapshot's `qa.json` and `statnett_crosscheck/sources.json` in `outputs/data_quality/hourly_2026/20261015T104603847132Z/`. |
| Load extension and historical wind | Local. Keep `Data/raw/analysis_2024_2026/load_extension_to_20261014/` and `Data/processed/wind_actual_no2_2025_hourly.csv`. The latter is read by the system-condition screening module. |
| NVE | Local. Keep `Data/raw/nve/hydrologiske_data.xlsx` for hydrological balance and `Data/raw/nve/hydrologiske_data_week37.xlsx` for usable inflow. Both use the `Export` sheet. |
| German series read when building the shared weekly dataset | Local. Keep `Data/processed/germany/20261015T134701878104Z/day_ahead_de_lu.csv` and `Data/processed/germany/load_generation_2024_2025/20261018T162423053264Z/germany_load_generation_2024_2025.csv`. |
| EMPS scenarios | Local. Keep `Data/raw/EMPS/krv-vestsyd.csv` and `Data/processed/emps/emps_weekly_prices.csv`. Step 01 uses the spelling `Data/raw/emps/`, which resolves to `EMPS` in the Windows workspace. Match the script's spelling on a case-sensitive filesystem. |
| Recent report exports and method diagram source | Local. Keep `outputs/analysis_2024_2026/`, `outputs/tables/analysis_2024_2026/`, `outputs/markov/` and `outputs/methodology_workflow/` as needed. GitHub includes earlier 1-hour and 15-minute exports and validation samples. |

A clean clone is sufficient to inspect the analysis code and run the unit
tests. Reproducing the study requires the local inputs above. Fresh API
downloads can reflect revisions to historical data. The report's LaTeX
source is maintained separately.

To rebuild the hourly data from the cached source files, run the following
in a working copy. The collection command can report incomplete coverage.
Check the quality report before reconciling the frozen 2026 snapshot.

```powershell
& $py -B analyse_2025.py hourly --offline
& $py -B analyse_2025.py collect-reserves --year 2026 --offline --snapshot 20261015T104603847132Z
& $py -B scripts/reconcile_afrr_2026.py
```

## Historical analysis

Start from the prepared hourly data and run these commands in order.
The first command reuses the cached load extension when it is available.

```powershell
& $py -B -m kraftanalyse.system_state_hydbal_2026
& $py -B -m kraftanalyse.high_reserve_price_events
& $py -B -m kraftanalyse.reserve_system_screening
```

The first command produces Figure 6.2.1 and the weekly system-condition CSV.
The second builds `weekly_high_reserve_price_master_2024_2026.csv`, the
shared input for the other historical results. The third calculates
correlations and paired-week counts. Historical outputs below are relative
to `outputs/analysis_2024_2026/` unless a different directory is given.

| Report result | Command | Main output |
| --- | --- | --- |
| Figures 6.1.1 and 6.1.2. Weekly mFRR and aFRR capacity prices and procured volumes | `& $py -B -m kraftanalyse.mfrr_combined_timeseries` | `mfrr_up_down_price_volume_weekly_2024_2026.pdf` and `afrr_up_down_price_volume_weekly_2024_2026.pdf`. Imports the display-gap helper from `reserve_price_volume_timeseries.py`, which also exports the individual direction figures. |
| Figure 6.1.3 and accompanying annual correlations. Capacity prices and volumes | `& $py -B -m kraftanalyse.reserve_price_volume` | `figure_no2_reserve_price_volume_scatter_2024_2026.pdf` and `no2_reserve_price_volume_correlations_2024_2026.csv`. |
| Figure 6.1.4 and accompanying correlations. Weekly mFRR and aFRR capacity prices | `& $py -B -m kraftanalyse.no2_mfrr_afrr_comparison` | `figure_no2_mfrr_afrr_up_timeseries_2024_2026.pdf`, the corresponding `down` PDF and `correlations_no2_mfrr_afrr_2024_2026.csv`. The report combines the two PDFs in LaTeX. |
| Figure 6.2.1. Load, day-ahead energy prices, hydrological balance and mFRR Up prices | `& $py -B -m kraftanalyse.system_state_hydbal_2026` | `system_state_hydbal_2026.pdf` and `system_state_hydbal_2026_weekly.csv`. |
| Table 6.2.1. Day-ahead energy prices, load and hydrological balance | `& $py -B -m kraftanalyse.reserve_system_screening` | Select the annual Pearson rows in `no2_reserve_system_correlations_2024_2026.csv`. The formatted local Pearson CSV in `outputs/tables/analysis_2024_2026/` covers these three variables. |
| Table 6.2.1. Usable inflow | `& $py -B -m kraftanalyse.no2_inflow_mfrr_scatter` | Produces the two mFRR correlations and sample sizes by year in the terminal and exports `figure_no2_inflow_mfrr_scatter_2024_2026.pdf`. It uses `nve_frame` from `process_local_sources_2025.py` to parse the NVE workbook. See the table assembly notes below. |
| Table 6.2.2. Day-ahead energy prices and procured reserve capacity | `& $py -B -m kraftanalyse.no2_day_ahead_reserve_volume` | `no2_day_ahead_reserve_volume_2024_2026.csv` and `no2_day_ahead_reserve_volume_2024_2026.tex`. The module also exports a scatter figure. |

**Table 6.2.1 assembly.** The system-condition screen leaves usable inflow out
of its export. The existing inflow module provides the mFRR results. Its
week-start join and annual pairwise Pearson calculation can also be applied to
`afrr_up_price` and `afrr_down_price` in the shared weekly CSV. The repository
has no exporter for the full four-product inflow rows as printed. Applying
the week-start join and pairwise calculation to the current local data gave
some coefficients that differed from the report at two decimal places. For
example, the recalculated 2025 usable inflow correlation with aFRR Up was
−0.30, compared with −0.25 in Table 6.2.1. The exact input version and sample
selection behind those rows still need confirmation.

For the supplementary Spearman exports, run
`& $py -B -m kraftanalyse.reserve_price_volume_table` after
`reserve_price_volume`, and `& $py -B -m kraftanalyse.reserve_system_correlation_table`
after `reserve_system_screening`. Both table modules expect their target files
to be absent, so use a working copy with an empty table destination.
`no2_mfrr_afrr_combined_timeseries.py` exports an alternative single PDF.

**Figure 4.1.1.** Run `& $py -B outputs/methodology_workflow/render_workflow.py`
using the local script to regenerate `workflow.svg`, `workflow.png` and
`workflow.mmd`. Table 4.2.1 documents the source variables and is assembled
in the report.
The background illustrations in Figures 2.1.1, 2.3.1, 2.3.2 and 3.1.1 are
attributed to external sources in the report.

## Markov price model

Run the scripts below in order using `& $py -B markov_model/<script>.py`.
Both branches are needed. Step 11 reads the earlier branch's outputs for
its comparison and regenerates transitions for the fixed outer groups.

| Step | Script | Output and role |
| --- | --- | --- |
| 1 | `01_prepare_emps.py` | Aggregates the 58 EMPS energy price scenarios to `Data/processed/emps/emps_weekly_prices.csv`. |
| 2 | `02_price_nodes.py` | Builds the original seven-node representation. |
| 3 | `03_transitions.py` | Counts scenario movements between adjacent weeks and divides by origin-node counts. |
| 4 | `04_validation.py` | Checks the original energy price representation and exports diagnostic tables and figures. |
| 5 | `05_reserve_price_regression.py` | Writes `historical_weekly_mfrr_prices.csv`, `mfrr_regression_coefficients.csv` and `mfrr_deterministic_weekly_baseline.csv` to `outputs/markov/`. The model uses the 2025 coefficients and reference curve. This step reads the original 2026 hourly CSV for its comparison regressions. |
| 6 | `06_reserve_price_correction.py` | Assigns reserve capacity prices to the original energy price nodes. Step 11 reads this output. |
| 7 | `02_price_nodes_fixed_tails.py` | Builds the report's seven energy price nodes, node counts and scenario assignments in `outputs/markov/fixed_tails_trial/`. |
| 8 | `11_compare_fixed_tails.py` | Reuses step 03 with the fixed-outer-group assignments and writes `emps_transitions.csv`. It assigns mFRR prices using the 2025 reference plus the fitted slope times the energy price deviation from the scenario-weighted weekly mean. The resulting CSV is `mfrr_node_dependent_prices_2025.csv`. |
| 9 | `12_export_fixed_tails.py` | Exports the report's corrected price figures in `outputs/markov/fixed_tails_trial/`. |

| Report result | Source and assembly |
| --- | --- |
| Figure 5.2.1. All 58 weekly EMPS energy price scenarios | `outputs/markov/emps_weekly_price_scenarios.pdf` is a local one-off export. To regenerate the plot, draw the 58 columns of `emps_weekly_prices.csv` against `week` as thin, semitransparent lines and overlay their row-wise mean. The repository has no dedicated plot script for this figure. |
| Table 5.4.1. Week 10 energy prices and week 10→11 transition probabilities | In `fixed_tails_trial/emps_transitions.csv`, select `week_from=10` and `week_to=11`. Use `node_from` for rows, `node_to` for columns, `probability` to three decimals and `start_node_count` for the scenario totals. Add week 10 prices from `fixed_tails_trial/emps_price_nodes.csv` to two decimals. The report table is assembled in LaTeX. |
| Figure 6.3.1. Corrected mFRR prices in model week 10 | Step 12 exports `mfrr_node_correction_example.pdf` in `fixed_tails_trial/`. |
| Figure 6.3.2. Range of modelled mFRR prices across all weeks | Step 12 exports `mfrr_weekly_price_min_max.pdf` in `fixed_tails_trial/`. The figure uses the full minimum-to-maximum range. Step 12 also exports a separate P10–P90 figure. |
| Table 6.4.1. Potential use of historical price relationships in ProdRisk | Qualitative synthesis assembled in the report. |

For the regression scatter plot, run
`& $py -B markov_model/09_plot_day_ahead_mfrr_scatter.py` after step 5.
For the supplementary transition summaries, run
`& $py -B -m kraftanalyse.reserve_price_persistence` and then
`& $py -B scripts/report_markov_transitions.py` after step 8. The helper
prints the week 10→11 matrix as percentages and also prints both 3×3
mFRR Up summaries.

## Procurement value calculations

- `& $py -B analyse_2025.py hourly --offline` builds the NO2 procurement
  value estimates for 2024–2025 through `hourly_data.py` and `hourly_plots.py`.
  See `outputs/hourly_2024_2025/tables/monthly_procurement_value.csv` and
  `outputs/hourly_2024_2025/figures/04_monthly_procurement_value_no_share.pdf`.
- `& $py -B analyse_2025.py national-mfrr` reads the local Statnett export
  `Data/raw/statnett/OtherReserves-mFRR-CM-2025.csv`. It writes
  `tables/statnett_national_mfrr_2025_monthly.csv` and
  `figures/meeting/12_statnett_national_mfrr_procurement_2025.pdf` under
  `outputs/hourly_2024_2025/`.
