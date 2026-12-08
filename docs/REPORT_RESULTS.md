# Gjenskape resultatene i prosjektoppgaven

Kjør fra prosjektroten med miljøet fra `requirements-analysis.txt`.
Eksemplene bruker PowerShell.

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:MPLBACKEND = "Agg"
& $py -B -m unittest discover -s tests
```

Kjør regenerering i en kopi med `Data/` og `outputs/` tilgjengelig. Flere
skript skriver til de samme filnavnene, også ved bruk av lokale data.
Git alene kan ikke gjenskape arbeidsmappen. Rådata, bearbeidede data og de
fleste resultater er lokale og utelatt fra Git.

## Inngangsdata

| Del | Bevarte filer |
|---|---|
| NO2 2024–2025 | `Data/raw/entsoe_hourly_2024_2025/`, Statnett-eksportene under `Data/raw/statnett/`, `Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv` og `outputs/hourly_2024_2025/tables/column_sources.json`. |
| NO2 2026 | Det lokale ENTSO-E-uttaket og hele bearbeidede snapshotet `Data/processed/hourly_2026/20261015T104603847132Z/`. Behold både original og avstemt timefil. Avstemmingen bruker `OtherReserves-aFRR-CM-2026.xlsx` og snapshotets kildekontroller. |
| Last og hydrologi | `Data/interim/NO_2_2025-09-06_2026-09-06_1h/load_actual_MW.csv`, `Data/raw/analysis_2024_2026/load_extension_to_20261014/` og NVE-arbeidsbøkene `hydrologiske_data.xlsx` (balanse) og `hydrologiske_data_week37.xlsx` (nyttbart tilsig). |
| Andre avhengigheter i uketabellen | De bearbeidede DE-LU-prisene og tysk residuallast som er angitt i `high_reserve_price_events.py` og `germany_no2_weekly_plots.py`. Vinddelen i `reserve_system_screening.py` leser `wind_actual_no2_2025_hourly.csv` og den eldre bearbeidede `system_state.csv`. |
| EMPS | `Data/raw/EMPS/krv-vestsyd.csv` og `Data/processed/emps/emps_weekly_prices.csv`. |

Timegrunnlaget for 2024–2025 kan bygges fra de lokale uttakene med
`& $py -B analyse_2025.py hourly --offline`. For et låst historisk uttak
brukes `collect-reserves --year 2026 --offline --snapshot 20261015T104603847132Z`
under `analyse_2025.py`, etterfulgt av `python -m scripts.reconcile_afrr_2026`
ved behov. Bruk de eksisterende bearbeidede filene for å kjøre bare
rapportanalysen. Lastutvidelsen i systemtilstandsskriptet bruker det lokale
mellomlageret når uttaket finnes.

## Historiske figurer og tabeller

Bruk `& $py -B -m kraftanalyse.<modul>` for modulene i tabellen.
Kjør de fire første radene i oppgitt rekkefølge når datagrunnlaget skal
bygges opp igjen. Hovedresultatene skrives til `outputs/analysis_2024_2026/`.

| Modul | Resultat |
|---|---|
| `system_state_hydbal_2026` | Firepanel med last, day-ahead, hydrologisk balanse og mFRR opp, og `system_state_hydbal_2026_weekly.csv`. |
| `high_reserve_price_events` | `weekly_high_reserve_price_master_2024_2026.csv`, den delte uketabellen. |
| `reserve_system_screening` | `no2_reserve_system_correlations_2024_2026.csv` med Pearson, Spearman og antall par, både per år og samlet. |
| `reserve_system_correlation_table` | Årlig Spearman-presentasjon og detalj-CSV med begge koeffisientene under `outputs/tables/analysis_2024_2026/`. Bruk tomt mål i en kontrollkopi. Skriptet avviser overskriving av eksisterende tabeller. Den bevarte Pearson-visningstabellen bruker Pearson-kolonnen fra screeningresultatet for day-ahead, last og hydrologisk balanse. |
| `reserve_price_volume_timeseries` | Enkeltfigurer med ukentlig reservepris og volum. |
| `mfrr_combined_timeseries` | Samlede opp/ned-figurer for både mFRR og aFRR med pris og volum. |
| `reserve_price_volume` | Spredningsplott for pris mot volum og CSV med samlede og årlige tall. |
| `reserve_price_volume_table` | Spearman-tabell for pris mot volum, med CSV og LaTeX. |
| `no2_mfrr_afrr_comparison` | Sammenligning av mFRR og aFRR, separate figurer og korrelasjonstabell. |
| `no2_mfrr_afrr_combined_timeseries` | Samlet opp/ned-figur med begge produktene. |
| `no2_inflow_mfrr_scatter` | Tilsigsspredningsplott 2024–2026. Årlig Pearson og antall uker skrives til terminalen. |
| `no2_inflow_mfrr_timeseries` | Tidsserie med tilsig, mFRR-pris og volum i 2025. |
| `no2_day_ahead_reserve_volume` | Day-ahead mot reservevolum, med figur, CSV og LaTeX. |
| `reserve_price_persistence` | Historiske prisgrenser og overgangstall. Kjør før rapportens 3×3-tabeller. |

Metodeflytskjemaet gjenskapes med
`& $py -B outputs/methodology_workflow/render_workflow.py`. Behold denne
mappen ved kopiering. Den inneholder både kildeskript og eksport.

## Markov

Kjør Python-filene i `markov_model/` i denne rekkefølgen:

1. `01_prepare_emps.py`, `02_price_nodes.py`, `03_transitions.py` og
   `04_validation.py` bygger og kontrollerer den opprinnelige grenens prisnoder.
2. `05_reserve_price_regression.py` skriver koeffisienter, regresjonsuker
   og fast referanseprofil. `06_reserve_price_correction.py` skriver
   korreksjonene for de opprinnelige nodene.
3. `02_price_nodes_fixed_tails.py` og `11_compare_fixed_tails.py` bygger de
   nye nodene, overgangene og de korrigerte reserveprisene. Steg 11 trenger
   resultatene fra både steg 05 og 06.
4. `12_export_fixed_tails.py` skriver uke 10-figuren og begge prisbåndene
   til `outputs/markov/fixed_tails_trial/`. Bruk
   `mfrr_node_correction_example.pdf` for uke 10 og
   `mfrr_weekly_price_min_max.pdf` for hele spennet. P10–P90 ligger i
   `mfrr_weekly_price_band.pdf`. `09_plot_day_ahead_mfrr_scatter.py`
   eksporterer regresjonsutvalget til hovedmappen `outputs/markov/`.

Kjør `& $py -B scripts/report_markov_transitions.py` for 7×7-tabellen
for uke 10 til 11 og de to 3×3-tabellene for mFRR opp. Skriptet skriver
tabellene til terminalen. Den faste profilen gir 51 overganger. De korrigerte
prisene gir 2 958 scenariooverganger. Begge bruker de samme grensene fra
den historiske persistensanalysen, omtrent 4,25 og 11,20 EUR/MW/h.

## Økonomiske figurer

- `& $py -B analyse_2025.py hourly --offline` gjenskaper NO2-figuren
  `outputs/hourly_2024_2025/figures/04_monthly_procurement_value_no_share.pdf`
  og `tables/monthly_procurement_value.csv` under samme resultatmappe.
- `& $py -B analyse_2025.py national-mfrr` leser Statnetts 2025-eksport
  og skriver `figures/meeting/12_statnett_national_mfrr_procurement_2025.pdf`
  og `tables/statnett_national_mfrr_2025_monthly.csv`.

Rapportens LaTeX-kilde ligger utenfor repositoriet. Sjekk filene i dens
`Figures/` mot eksportene over før du erstatter dem. Figuren som er vist
som `mfrr_node_correction_fixed_intervals.pdf` i rapportutkastet, har et
annet navn enn eksporten fra skript 12.
