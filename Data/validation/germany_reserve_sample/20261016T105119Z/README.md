# German reserve-capacity sample validation

Retrieved 2026-10-16. Scope: 15–17 January 2025, Europe/Berlin.
No production pipeline, existing processed data or figures were changed.

## Requests and raw evidence

Eight immutable ZIP responses contain 24 XML documents. Each ZIP has a JSON
sidecar containing the non-secret request parameters and SHA-256 checksum.
Requests reuse the existing get_key(), EntsoeRawClient and request_with_retry().
No credentials are recorded.

Document A81, business B95, daily agreement A01; process A47 for mFRR and A51
for aFRR. Up A01 and Down A02 are returned in the same response.
Domains: 50Hertz 10YDE-VE-------2; Amprion 10YDE-RWENET---I;
TenneT 10YDE-EON------1; TransnetBW 10YDE-ENBW-----N.
The DE-LU scheduling-area web view was empty for 15 January 2025.
This is not proof that DE-LU is empty throughout all years.

## Native representation

sample_native_steps.csv retains every original A03 change point and its
validity interval, not an hourly resampling. Period resolution is PT15M;
positions 1,17,33,49,65,81 describe six four-hour blocks each day.
The next position, or XML Period end, defines the end of a constant step.
Raw Periods and all original metadata remain available in the ZIP XML.
All sample blocks last four hours. This must not be hard-coded for future data.

Currency EUR, quantity MAW (MW), price category A06 (Average), source A04
(Generation), standard product A01. The UI specifies EUR/MW/ISP. Thus the
sample price is per 15-minute ISP, not per four-hour product and not per hour.
Multiplying by four gives an hourly price rate; this transformation was only
used in the validation table. Original prices remain unchanged.

## Regelleistung comparison

The four reference XLSX files are the official aggregated results and anonymous
capacity-market bid lists for aFRR/mFRR on 15 January 2025. Their source URLs
and checksums are in JSON sidecars. Do not confuse offered capacity in the
aggregated export with allocated capacity in the anonymous bids.

comparison_20250115.csv checks all 24 product/direction blocks that day:
- Sum of the four ENTSO-E zone volumes equals the sum of ALLOCATED_CAPACITY_[MW]
  for COUNTRY=DE exactly in every block.
- ENTSO-E prices are identical across the four zones for every sample block.
  They must not be summed across zones.
- Regelleistung GERMANY_AVERAGE_CAPACITY_PRICE is the awarded-volume-weighted
  mean of German allocated bid prices, within its published two-decimal rounding.
- ENTSO-E price times four agrees with that published average within 0.02
  EUR/MW/h. The quarter-hour price is within 0.005 EUR/MW/ISP of the published
  hourly mean divided by four. Two-stage rounding explains the small differences;
  the exact internal publisher rounding algorithm has not been independently verified.
- German allocated capacity is not necessarily German reserve demand, because
  cross-border procurement is possible (already relevant for aFRR with Austria).

## QA and limitations

qa_summary.json records 288 native steps, 18 per product/area/direction,
complete continuous coverage, no missing fields, duplicate keys or negative
volumes. All downloaded raw file checksums were verified.
Only 15 January was cross-checked against Regelleistung; 16–17 January received
structural/coverage QA. No full-history availability or revisions audit was done.
No 2024 or 2026 API data were downloaded.

## Official definitions and changes

- https://transparencyplatform.zendesk.com/hc/en-us/articles/12826309684756-Amount-and-Prices-Paid-of-Balancing-Reserves-Under-Contract-17-1-B-C
- https://www.regelleistung.net/de-de/Anbieter-werden/Ausschreibungs-und-Gebotsverfahren
- https://www.regelleistung.net/en-us/News/Detail/16078/alpaca-bestaetigung-des-go-live-datums
- https://www.regelleistung.net/de-de/Marktinformationen/Laufende-Projekte/FlexRL

German aFRR/mFRR capacity is pay-as-bid, with daily auctions and four-hour
products in the sample. Capacity is separate from balancing-energy activation.
ALPACA includes Czech participation from delivery 3 September 2025, extending
existing German/Austrian aFRR cooperation. Country-specific awarded volume
must be distinguished from total cooperation procurement and national demand.
FlexRL plans shorter products; the official update dated 8 October 2026 reports
implementation delay. Do not assume a completed transition to 15-minute
capacity products merely from the XML PT15M reporting resolution.

Recommendation: use ENTSO-E as a possible harmonized source, with Regelleistung
as the German economic-definition/precision reference. Before full-history
implementation, check representative 2024/2026 dates, ALPACA boundaries, DST,
domain continuity and rounding. Prices are conceptually similar to NO2 capacity
prices but pay-as-bid awarded averages must not be treated as marginal prices.
