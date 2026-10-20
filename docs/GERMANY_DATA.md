# DE-LU day-ahead: native delivery intervals

Run `python analyse_2025.py germany-day-ahead` from the project root.
Each new run creates a snapshot with a dynamically determined exclusive end:
today's midnight in Europe/Berlin. Start is 2024-01-01 local midnight.
Prices for ongoing/future delivery days are excluded. The latest complete
published day is reported separately; earlier gaps are still reported.

Resume using `--snapshot ID`, or rebuild without network using
`--offline --snapshot ID`. A snapshot retains its original date boundaries.
Use a new snapshot to obtain source revisions. API keys use the existing .env/environment setup.

Source: ENTSO-E A44 day-ahead, DE_LU = 10Y1001A1001A82H, EUR/MWh.
Explicitly request SDAC sequence 1, not the separate EXAA sequence 2 auction.
The initial unfiltered request returned both, including EXAA quarters in 2024;
the shared overlap validator rejected it. This exploratory raw response remains
in snapshot 20261015T134305939430Z and is not used in the processed dataset.
The installed entsoe-py Pandas client's SDAC selection confirms sequence 1;
we use the raw client to avoid its automatic resampling and extra-day requests.
See https://github.com/EnergieID/entsoe-py/issues/422 for the library's explanation.
The installed client mapping is checked before requesting data; XML geography,
unit and business type are validated. Source references:
https://www.smard.de/en/15-minute-wholesale-prices-available-218078
https://gitlab.entsoe.eu/transparency/xml-examples

Raw XML and request metadata: `Data/raw/germany/entsoe/<snapshot>/`.
Within a snapshot, each year has its own folder. Up to three years are fetched
concurrently using the existing fetch_one function with 14-day request chunks.
Parsed intervals: `Data/interim/germany/<snapshot>/day_ahead_intervals.csv`.
Processed: `Data/processed/germany/<snapshot>/day_ahead_de_lu.csv`.
QA: `outputs/germany/quality/<snapshot>/`.

CSV fields: delivery_start_utc, delivery_end_utc (exclusive), price_eur_mwh,
delivery_start_local, delivery_end_local (Europe/Berlin including offset),
resolution_minutes, unit, bidding_zone, area_eic.
Hourly periods are expected before 2025-10-01 local, 15-minute periods thereafter.
No hourly aggregation or interpolation is performed. Explicit A03 source steps
are expanded at their published base resolution, never across unspecified gaps.
Negative prices and extremes are retained. Exact duplicate intervals are removed
by the shared validator; duplicate raw points are reported before this removal.
Conflicting overlaps are rejected, not arbitrarily selected.

QA includes expected/valid counts per local delivery day, missing and unexpected
intervals, duplicate raw points, min/max, native resolutions, source hashes and
request issues. Exit code 2 indicates incomplete/unexpected coverage or request
issues, not successful full coverage. DST expectations use actual local-day
length (23/24/25 hours or 92/96/100 quarters). Transition checks cover elapsed
DST dates and the October 2025 resolution change.

Source examples cover 2024, September/October 2025 and 2026 where available.
Manually select DE-LU and the matching local delivery date and interval in
ENTSO-E/SMARD. Compare the original resolution and EUR/MWh price, not a daily
or hourly average. SMARD is not an independent upstream source for these prices.

## Validated first complete snapshot

`20261015T134701878104Z` covers local 2024-01-01 through 2026-10-14:
51,719 intervals, zero missing prices/intervals, zero unexpected intervals and
zero processed duplicate intervals. There are 75 original XML responses.
Overlapping responses contain 2,186 repeated source-point groups (4,372 rows,
2,186 redundant copies), all with identical prices across files. These are not
additional delivery observations. Prices range from -499.99 to 936.28 EUR/MWh.
The preceding interrupted snapshots remain preserved but are not inputs to this
complete snapshot.

The 2025-09-30 delivery day contains 24 hourly prices; 2025-10-01 contains 96
quarter-hour prices. All elapsed DST transition days have complete coverage.
The October 2026 DST transition is beyond this snapshot's delivery boundary.
An offline rebuild with API-client construction forbidden produced a byte-identical
processed CSV and preserved all 75 raw XML SHA-256 hashes. All 32 repository tests
passed. Manual ENTSO-E/SMARD example checking is still for the user; no automated
SMARD comparison was performed.

Example: local 2024-01-15 12:00–13:00 is UTC 11:00–12:00, 83.86 EUR/MWh.
In the 2024/DE_LU raw response `20240114T2300_20240128T2300.xml`, the daily
period starts at 2024-01-14T23:00Z, resolution PT60M, sequence 1, curve A03.
Point position 13 has price.amount 83.86: start + (13-1)*1 hour = 11:00Z.
