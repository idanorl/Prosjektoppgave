# National mFRR CM QA: January 2025

Separate validation only. Existing analysis files, processed data and figures were not changed.
Run: `.venv\Scripts\python.exe scripts/validate_national_mfrr_january_2025.py --offline`
Omit --offline to download any missing QA cache. Keys use existing environment/.env setup and are never logged.

Scope: NO1–NO5, Up and Down, A81/B95/A47, Daily A01 contracts, EUR/MAW, PT60M.
Local delivery month: 2025-01-01 00:00 to 2025-02-01 00:00 Europe/Oslo (exclusive end).
Price is per MW per hourly delivery. Value = price * volume; no extra duration factor, FX conversion or gap filling.
Newest revisions per document use the existing parser. Explicit A03 steps are expanded by that parser.
Identical duplicates are counted in the manifest; conflicting timestamps are excluded and reported in QA.
Raw ZIPs and request metadata are under raw/, separate from production raw data.

Outputs: area_direction_month.csv; delivery_period_values.csv; quality_checks.csv; totals.json;
missing_periods_ZONE_DIRECTION.csv; download_manifest.json.
All ten series have 744 paired hours; no gaps, duplicates, missing prices/volumes or negative volumes.
NO2 Up and Down totals match the existing monthly procurement table to floating-point precision.

National Up: 36,629,922.23 EUR. Down: 1,043,780.66 EUR. Total: 37,673,702.89 EUR.
NO2 Up: 21,834,409.96 EUR. Down: 402,055.42 EUR. Total: 22,236,465.38 EUR.
NO2 share: 59.023838%.

## Statnett comparison status
Statnett monthly report January 2026, Figure 8 (page 8 printed / PDF page 9),
contains national monthly mFRR CM procurement costs including January 2025:
https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/marked/reservemarkeder/mfrr/manedsrapport-mfrr---januar-2026.pdf
The report describes national Up + Down costs in NOK. The exact January 2025
NOK value has not been extracted/verified here. No numerical agreement or magnitude
validation against Statnett is claimed: currencies differ and conversion is explicitly deferred.
Before comparing, verify daily CM scope, delivery-month boundaries, settlement adjustments,
and whether seasonal contracts are included in the reported cost.
ENTSO-E definition: https://transparencyplatform.zendesk.com/hc/en-us/articles/12826309684756-Amount-and-Prices-Paid-of-Balancing-Reserves-Under-Contract-17-1-B-C
