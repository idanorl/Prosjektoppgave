# Integration of Reserve Markets into Hydropower Scheduling

**Ida Norland**

NTNU · Specialization Project · Autumn 2026

## Project overview

This project examines how reserve capacity prices and procured volumes can be represented in stochastic hydropower scheduling in ProdRisk. It combines a historical analysis of the Norwegian bidding zone NO2 with a simplified Markov price model.

- **Historical analysis.** Weekly data from 2024 to the available part of 2026 are used to study upward and downward mFRR and aFRR capacity prices and procured volumes. The analysis compares these market outcomes with day-ahead energy prices, load, usable inflow and hydrological balance.
- **Markov price model.** The model groups 58 simulated EMPS energy price scenarios into seven price nodes per week and estimates transitions by tracking the scenarios across weeks. Linear relationships estimated from 2025 NO2 data are used to adjust the historical weekly reference prices for upward and downward mFRR at each energy price node.

## Data sources

| Source | Data used |
| --- | --- |
| ENTSO-E Transparency Platform | Day-ahead energy prices, load and reserve capacity prices and volumes |
| Statnett | Reserve market exports for source checks, reconciliation and procurement value calculations |
| NVE | Weekly usable inflow and hydrological balance |
| EMPS | 58 simulated energy price scenarios for VESTSYD, used as a proxy for NO2 |

The report workflow uses local data snapshots and selected intermediate outputs. A fresh clone needs these files in the locations listed in the [reproduction guide](docs/REPORT_RESULTS.md).

## Repository structure

| Path | Contents |
| --- | --- |
| `analyse_2025.py`, `kraftanalyse/` | Data collection, processing, historical analysis and plotting |
| `markov_model/` | EMPS price preparation, node construction, transition estimates and reserve price adjustments |
| `scripts/`, `configs/` | Report utilities, source validation and configuration |
| `Data/`, `outputs/` | Local inputs, processed data, figures and tables |
| `docs/`, `tests/`, `archive/` | Documentation, automated tests and archived analyses |

## Installation

The project was verified with Python 3.12. From the repository root in PowerShell, create an environment and install the pinned dependencies from [requirements-analysis.txt](requirements-analysis.txt).

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-analysis.txt
& $py -B -m unittest discover -s tests
```

Live ENTSO-E requests require `ENTSOE_API_KEY` in the environment or in a local, Git-ignored `.env` file.

## Reproducing the report results

Use the [report reproduction guide](docs/REPORT_RESULTS.md) to find the
command, inputs and output files for each figure and table. The guide
covers the historical weekly analysis, correlations, energy price node
construction, transitions, regressions and Markov price figures.

The GitHub repository contains the analysis code and some earlier data
extracts. The report also requires local ENTSO-E snapshots, Statnett and
NVE exports, EMPS scenarios and selected intermediate files. The guide
lists these inputs and identifies figures and tables assembled manually.
