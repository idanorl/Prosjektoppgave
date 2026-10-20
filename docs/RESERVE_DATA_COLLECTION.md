# NO2 reserve-capacity collection for an elapsed year or partial year

This is data collection, processing and QA only. No plots, correlations or
procurement-value calculations are invoked. Existing 2024–2025 files stay unchanged.

## Commands

```powershell
.\.venv\Scripts\python.exe analyse_2025.py collect-reserves --year 2026
.\.venv\Scripts\python.exe analyse_2025.py collect-reserves --year 2026 --snapshot <ID>
.\.venv\Scripts\python.exe analyse_2025.py collect-reserves --year 2026 --offline --snapshot <ID>
```

The first command creates a fresh timestamped snapshot. The second resumes an
interrupted snapshot, reusing cached responses and requesting missing chunks.
The third rebuilds from the same snapshot without network calls. Resume and
offline rebuild retain the original saved period and chunk size. To obtain
later dates or revised source values, omit `--snapshot` to create a new snapshot.
Each fresh run requests the elapsed period again, deliberately avoiding mutation
of earlier source snapshots. No credentials are printed. Keys use the existing
environment/local `.env` setup.

## Period and folders

Start: 1 January of the selected year, local midnight. Exclusive end: the earlier
of today's Europe/Oslo midnight and 1 January of the next year. The current day
is excluded, even if future day-ahead or capacity records are already published.
Past years use complete-year bounds; future years/no completed days are rejected.

- Raw responses: `Data/raw/entsoe_hourly_<year>/<snapshot>/`
- Native/normalised intervals: `Data/interim/hourly_<year>/<snapshot>/`
- Hourly dataset: `Data/processed/hourly_<year>/<snapshot>/combined_hourly_<year>.csv`
- QA and provenance: `outputs/data_quality/hourly_<year>/<snapshot>/`

Raw XML/ZIP payloads are preserved. Existing download helpers also write request
metadata and attempt manifests. Rebuilding can refresh derived outputs and attempt
metadata, but never edits the cached source XML/ZIP payloads. An interrupted run
can leave an incomplete snapshot; do not assume that a folder denotes success.

Separate annual datasets avoid changing historical analyses or requiring 2026
Statnett, load, wind or NVE files. Processing code is year-independent; it reuses
`fetch_one`, `download_capacity`, `parse_capacity`, and `aggregate` rather than
duplicating their market/interval definitions.

## Existing pipeline and column mapping

The historical `hourly_data.configuration`, local Statnett inputs and output
paths are fixed to 2024–2025. Its lower-level download and interval functions
already accept explicit date bounds. The new data-only command calls those
lower-level functions, without invoking historical analysis or Statnett fallback.

| Variable / processed column | Request and processing | Unit |
|---|---|---|
| `da_price_no2_eur_mwh` | `query_day_ahead_prices` through `fetch_one`; XML `parse_xml`, then `aggregate` | EUR/MWh |
| `mfrr_up_price_eur_mw` | A81/A47, Up, `procurement_Price.amount` | EUR/MW per delivery hour |
| `mfrr_up_volume_mw` | Same request, `quantity` | MW |
| `mfrr_down_price_eur_mw` | A81/A47, Down, `procurement_Price.amount` | EUR/MW per delivery hour |
| `mfrr_down_volume_mw` | Same request, `quantity` | MW |
| `afrr_up_price_eur_mw` | A81/A51, Up, `procurement_Price.amount` | EUR/MW per delivery hour |
| `afrr_up_volume_mw` | Same request, `quantity` | MW |
| `afrr_down_price_eur_mw` | A81/A51, Down, `procurement_Price.amount` | EUR/MW per delivery hour |
| `afrr_down_volume_mw` | Same request, `quantity` | MW |

All series are ENTSO-E NO2, domain `10YNO-2--------T`. Capacity calls reuse
`query_contracted_reserve_prices_procured_capacity`, daily agreement A01 and
business type B95. Up/Down are A01/A02 direction codes. These are capacity
records, not activation-energy data. Actual response fields are exported to
`source_response_fields.csv`, including units, domains and native resolution.

## Example: mFRR CM Up

1. `collect-reserves` passes the frozen UTC request window to `download_capacity`.
2. The existing client requests contracted capacity with process A47 and agreement A01.
3. Original ZIP responses are saved under `NO_2/capacity_mfrr_A81_A01/` in the snapshot.
4. `parse_capacity` validates A81, A47, B95, agreement, domain, direction, EUR and MAW,
   and requires PT60M. It selects the highest revision within each document identity.
5. Explicit step curves apply until the next point. This is source interpretation,
   not missing-data interpolation. Conflicting market records are excluded and logged.
6. The Up subset's `price_eur_mw` is aligned on the UTC hour grid as
   `mfrr_up_price_eur_mw`. Missing hours stay missing.

Use a processed UTC timestamp, direction and product to find its request window
in `download_manifest.json`; the manifest identifies the raw response and document
metadata. `qa.json` provides source-file hashes and the processed-file hash.

## Time, units and missing values

The index is UTC interval start; `time_local` includes the explicit Europe/Oslo
offset. Daylight saving therefore preserves 23/25-hour local days and distinct UTC
hours. Hourly endpoint means interval start, while QA also reports interval end.

Day-ahead native intervals are saved before hourly aggregation. Values are
weighted by interval overlap and require full within-hour coverage. Coarser
source observations do not create artificial hourly values. Historical day-ahead
data contained PT15M and PT60M; current response resolution is reported separately.

Capacity parsing accepts only PT60M. A different resolution is a validation issue,
not permission to resample a capacity price with unverified settlement semantics.
The raw response remains available. No duration multiplication or cost calculation
is performed by this command. Capacity units retain the historical interpretation;
unchanged API fields alone do not prove that market rules are unchanged in 2026.

No series is truncated to another series' endpoint. The table spans all elapsed
requested hours, with separate missing values and latest observations. The latest
complete day is reported per variable and does not imply complete earlier history.
No interpolation, extrapolation, zero filling, winsorisation or source fallback occurs.

## QA and limitations

`coverage.csv` includes product, direction, area, unit, native and output resolution,
first/last valid UTC timestamp, last interval end, latest complete local date,
counts, missing hours, coverage, extrema and negative-value counts. Prices may
legitimately be negative; flags are not automatic corrections. Negative capacity,
infinities, wrong units, overlaps and invalid durations are rejected by existing
validators. The manifest records rejected chunks and capacity conflicts.

`daily_coverage.csv` exposes changes/gaps in availability and DST day lengths.
`missing_intervals.csv` lists missing variable/hour pairs. `schema_comparison.csv`
compares source, geography, units and native resolution with historical metadata.
Check the manifest as well as aggregate coverage: discarded conflicting or duplicate
source records are different from duplicate timestamps in the finished table.

Exit code 0 means complete requested hourly coverage and no non-success manifest
records. Exit code 2 means missing/rejected/unavailable data requiring review; outputs
remain useful for inspection but must not be labelled complete. Abrupt failures can
leave raw-only partial snapshots. The source may publish or revise data later.

Before combining years, verify changes to market rules and price-unit interpretation
against primary sources. This task checks the response schema and data coverage,
not economic equivalence of market arrangements across years.

## Validated snapshot: 15 October 2026

### Subsequent Statnett-supported reconciliation

Run `python scripts/reconcile_afrr_2026.py` to reproduce the separately saved
`combined_hourly_2026_reconciled.csv` in the same processed snapshot directory.
The original `combined_hourly_2026.csv` and original QA remain unchanged.
This fixed-snapshot script verifies source hashes and rereads the Statnett workbook.
It selects exactly one excluded ENTSO-E candidate per hour/direction whose price
AND volume match Statnett (absolute tolerance 1e-8), covering 29 April's 24 hours.
Only missing cells are filled: 96 values across the four aFRR columns.
The source selection is corroborated, not interpolated; the meaning of other
conflicting documents remains unresolved. The source parser itself is unchanged.

The new dataset adds `afrr_up_source` and `afrr_down_source` flags. Per-cell changes,
source hashes and new coverage are under the snapshot QA folder's
`statnett_reconciled/`. All nine numerical series in this new version have 6,887
valid hours (100% over 1 January–14 October 2026). This does not extend the date range
or claim full-calendar-year coverage. The original snapshot limitations below
continue to describe the unmodified original dataset.

Snapshot ID: `20261015T104603847132Z`. Requested period: 1 January 2026 00:00
through 15 October 2026 00:00 exclusive, Europe/Oslo (6,887 hours).
Downloaded 21 XML responses for day-ahead and 42 ZIP responses for mFRR/aFRR.
Actual response fields confirm PT15M day-ahead and PT60M capacity, NO2, EUR,
A81/A47 or A81/A51, B95 and daily agreement A01. No energy-activation series is used.

All nine variables start at 1 January 00:00 and have their last hourly start at
14 October 23:00 local time. Their latest complete local day is 14 October.
Day-ahead and the four mFRR columns contain 6,887 valid hours (100%). The four aFRR
columns contain 6,863 hours (99.6515%). The entire local day 29 April is excluded
because distinct source documents contain conflicting time/direction records.
The manifest preserves 131 distinct conflicting records covering 48 hour/direction
keys; these correspond to 24 missing hours in each of four processed columns.
Do not resolve this by summing records or choosing the latest document without
verifying the meaning of the separate market records.

There are no duplicate processed timestamps, negative volumes or rejected units.
The existing capacity parser removed 3,661 identical source rows across downloaded
responses. Day-ahead has 57 negative hourly prices, retained without correction.
The 29 March daylight-saving day has 23 expected hours; the autumn transition is
outside this snapshot. The original 2024–2025 hourly dataset's SHA256 is unchanged.

The complete dataset is therefore NOT labelled complete: the command returns code 2
for the aFRR gaps/conflict manifest. This is a QA outcome, not a request to fill data.
An earlier interrupted snapshot `20261015T104533002663Z` was retained; use the
validated snapshot above. Later source revisions require a new snapshot.

Rebuild this exact snapshot:

```powershell
.\.venv\Scripts\python.exe analyse_2025.py collect-reserves --year 2026 --offline --snapshot 20261015T104603847132Z
```
