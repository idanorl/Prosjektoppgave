# TenneT ENTSO-E capacity prices, 2024 and 2025 separately

Download and process the four mFRR/aFRR Up/Down capacity-price series:

```powershell
python -m kraftanalyse.germany_capacity_prices_2024
```

The default period remains German delivery time 1 January 2024 inclusive through
1 January 2025 exclusive. For 2025 use the same module:

```powershell
python -m kraftanalyse.germany_capacity_prices_2024 --year 2025
```

This selects 1 January 2025 inclusive through 1 January 2026 exclusive.
Only 2024 and 2025 are supported; no 2026 deliveries can be downloaded.
It requests only TenneT (`10YDE-EON------1`) in monthly chunks, using the
existing API-key loader and retry function. No other control areas or
Regelleistung endpoints are called.

Raw ZIPs and request/checksum metadata are written under
`Data/raw/germany/capacity_prices_<year>/<snapshot>/`. Existing raw files are
verified and never overwritten. A81 responses include quantity, but this
module does not read or export quantity values.

The price-only CSV and QA JSON are written under
`Data/processed/germany/capacity_prices_<year>/<snapshot>/`.
They explicitly identify the TenneT publication, not a proven Germany-wide
series. No figures, correlations, interpolation or temporal aggregation are made.

## Intervals and price basis

An A03 point applies from its position until the next point, or Period end.
These explicit intervals are retained without merging equal neighbouring
prices. Source resolution, position, Period bounds and document identity are
retained for audit. Unexpected product boundaries are flagged; they are not
forced into four-hour intervals. A01 observations retain their native step.

Only the reference-validated combination PT15M/A03/A06, EUR, MAW, daily B95,
standard product A01 and source A04 permits the conversion:

`price [EUR/MW/h] = source_price [EUR/MW/15-minute ISP] * 4`.

The original price is retained separately. This normalizes the price rate;
it is not the payment for an entire four-hour block. Unknown conventions
retain their source number with an explicit unverified-unit flag.
Actual interval duration is calculated in UTC. A local 00–04 block can last
three or five real hours at a daylight-saving change.

## Reproduce an existing snapshot without network

```powershell
python -m kraftanalyse.germany_capacity_prices_2024 --offline --snapshot 20261016T114418848167Z
```

Omit `--offline` while retaining `--snapshot` to resume missing monthly files.
The module checks raw hashes before reuse. Identical duplicate source blocks
are counted and deduplicated; conflicting duplicates and overlaps stop processing.
Missing values, uncovered intervals and unfamiliar structures are reported.

The separate script `scripts/validate_german_capacity_samples.py` belongs to
the earlier, broader validation request. It is not called by this workflow.

## Observed 2024 results

The snapshot covers all 8,784 elapsed hours of 2024 for all four series, with
no missing prices, coverage gaps or duplicate block keys. Counts: mFRR Up
2,195; mFRR Down 2,191; aFRR Up and Down 2,196 each. All source resolutions
are PT15M and all prices satisfy the verified conversion convention.

Six mFRR A03 steps span eight hours (Up: 23 October; Down: 10, 11, 26 and
30 November, and 30 December). Their source structure is preserved and
flagged. These are NOT evidence that the market switched to eight-hour
products. Compression of unchanged values is a possible explanation, but
actual product boundaries cannot be recovered from those steps alone.
Consequently the six flagged rows are published price-validity intervals,
not conclusively validated individual market-product blocks. Resolving that
distinction is deferred by the user: these 2024 flags remain accepted and unchanged.

## Reproduce the 2025 snapshot

```powershell
python -m kraftanalyse.germany_capacity_prices_2024 --year 2025 --offline --snapshot 20261016T120306010436Z
```

The parser, price conversion and boundary flags are shared with 2024. Year
selection changes only request/filter/QA boundaries and separate output paths.
The 2024 files are not regenerated or modified when running 2025.

2025 snapshot QA: 2,190 intervals each for mFRR Up, aFRR Up and aFRR Down;
2,186 for mFRR Down. The first three cover 8,760 hours. mFRR Down covers
8,756 hours: 21 July 2025 12:00–16:00 Europe/Berlin is absent, not filled.
Three mFRR Down eight-hour source steps have unresolved product boundaries:
13 February 08:00–16:00, 15 March 00:00–08:00 and 12 August 00:00–08:00
(local time). They remain flagged, not interpreted as eight-hour market products.
No missing price fields or duplicate keys were found in returned intervals.
Publication metadata and units match 2024; the same conversion applies.
Offline regeneration gives identical CSV bytes and leaves raw responses unchanged.
