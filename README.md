# Kraftanalyse: NO2 i 2025

Prosjektet sammenligner Statnetts mFRR CM opp-pris med døgnmarkedspris,
landbasert vind og nyttbart tilsig. Start med `analyse_2025.py`.
Analysen er retrospektiv: korrelasjon dokumenterer ikke årsakssammenheng.

## Kjør hovedanalysen

Bruk prosjektets Python-miljø. Kjør kommandoene fra prosjektroten:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-analysis.txt
.\.venv\Scripts\python.exe analyse_2025.py --help
.\.venv\Scripts\python.exe analyse_2025.py download
.\.venv\Scripts\python.exe analyse_2025.py analyse
```

`download` henter døgnmarkedspris, faktisk vind og vindprognose fra ENTSO-E.
API-nøkkelen leses fra `ENTSOE_API_KEY` i miljøet eller prosjektets `.env`.
En eldre reservefunksjon kan fortsatt lese nøkkelen fra `Test_entsoe.py`.
Ikke legg nøkler i nye Python-filer eller versjonskontroll.

Statnett- og NVE-eksportene må ligge her før `analyse` kjøres:

- `Data/raw/statnett/OtherReserves-mFRR-CM-2025.csv`
- `Data/raw/nve/hydrologiske_data.xlsx`, ark `Export`

`analyse` bruker bare lokale data. Kommandoen validerer og behandler Statnett
og NVE, oppdaterer deres filer i `Data/processed`, og lager tabeller og figurer
i `outputs/review_2025`. Råfilene endres ikke. Nye kjøringer erstatter tidligere
resultater med samme navn; kopier resultatmappen hvis en versjon skal bevares.
Manglende ENTSO-E-filer gir manglende verdier og redusert dekning i analysen.

## Valgfri nedlasting

```powershell
.\.venv\Scripts\python.exe analyse_2025.py download --product day-ahead
.\.venv\Scripts\python.exe analyse_2025.py download --product wind --chunk-days 7
.\.venv\Scripts\python.exe analyse_2025.py download --offline
```

`--offline` bygger timefiler fra eksisterende lokale råuttak; det betyr ikke
at kommandoen er skrivebeskyttet. Bruk samme bolkstørrelse som ved nedlasting
for å gjenbruke de samme uttakene. Ufullstendige timefiler får `_partial.csv`
og kommandoen returnerer avslutningskode 2. Dekning og uttaksstatus lagres i
`outputs/review_2025/downloads/`.

2025-arbeidsflyten er fortsatt spesifikk for NO2 og kalenderåret 2025.
Å endre bare konfigurasjonens år eller område er ikke nok: lokale kilder,
filnavn og kalendergrenser må også tilpasses før andre perioder analyseres.

## Hvor ligger hva?

| Fil/mappe | Ansvar |
|---|---|
| `analyse_2025.py` | Felles kommandolinje: nedlasting eller lokal analyse |
| `kraftanalyse/download_entsoe_2025.py` | ENTSO-E-uttak, timeaggregering og dekningsrapport |
| `kraftanalyse/process_local_sources_2025.py` | Validering og behandling av Statnett og NVE |
| `kraftanalyse/analyse_correlations_2025.py` | Sammenstilling, ukeanalyse, korrelasjoner og figurer |
| `kraftanalyse/fetch.py` | Felles API-kall, nye forsøk og mellomlager |
| `kraftanalyse/intervals.py` | Tolkning av intervaller, enheter og tidsvekting |
| `configs/no2_2025.json` | ENTSO-E-produkter og periode for årsanalysen |
| `scripts/` | Valgfrie inspeksjons- og diagnoseverktøy |
| `Data/raw/` | Kildedata som skal bevares |
| `Data/interim/` | Normaliserte ENTSO-E-intervaller |
| `Data/processed/` | Bearbeidede time- og ukedata |
| `outputs/review_2025/` | Figurer, analysetabeller og kvalitetsrapporter |
| `tests/` | Tester med syntetiske data uten nettverk |
| `legacy/` | Historisk prototype, utenfor hovedarbeidsflyten |

De viktigste figurene er `2025_weekly_overview.png` og
`2025_correlations.png`; begge lagres også som PDF.
Se [dataordboken](docs/DATA_DICTIONARY_2025.md) for enheter og analysevalg.

## Hva skjedde med de gamle filnavnene?

| Tidligere inngang | Bruk nå |
|---|---|
| `scripts/03_download_day_ahead.py` | `analyse_2025.py download --product day-ahead` |
| `scripts/04_download_wind.py` | `analyse_2025.py download --product wind` |
| `scripts/07_analyse_2025.py` | `analyse_2025.py analyse` |
| `scripts/02_process_mfrr_cm.py` og `scripts/06_process_nve_hydrology.py` | Behandling inngår i `analyse_2025.py analyse` |
| `scripts/01_inspect_mfrr_cm.py` | `scripts/inspect_statnett_mfrr.py` |
| `scripts/05_inspect_nve_hydrology.py` | `scripts/inspect_nve_hydrology.py` |
| `run_analysis.py` | `analyse_system_state.py` |
| `analyse_entsoe.py` | `legacy/analyse_entsoe.py` |

De fem små kjøreinngangene er erstattet av hovedkommandoen. Lukk gamle faner
og oppdater eventuelle egne IDE-kjørekonfigurasjoner til de nye navnene.
`Test_entsoe.py` er et eldre eksperiment og er ikke del av hovedarbeidsflyten.

## Feilsøking og andre analyser

Inspeksjonsskriptene skriver kildeoversikter til terminalen og endrer ingen
kildedata. `scripts/diagnose_entsoe.py` gjør nettverksforespørsler og skriver
`outputs/review_2025/entsoe_diagnostic.json`; det trengs bare ved feilsøking.

`analyse_system_state.py` er en separat, valgfri analyse av last,
prognosefeil, flyt og scenarioer. Den har andre spørsmål og standardperiode
enn 2025-analysen. Se [egen veiledning](docs/SYSTEM_STATE.md).
Prototypen i `legacy` beholdes som historikk og bruker motsatt fortegn for
prognosefeil. Bruk den ikke som parallell kilde til årsanalysens resultater.

## Hold prosjektet ryddig

Legg gjenbrukbare beregninger i `kraftanalyse`, ikke i flere kopierte
kjøreskript. Dokumenter nye variabler i dataordboken og nye analysevalg i
metodedokumentasjonen. Gi nye analyser egne resultatmapper. Bevar rådata og
bruk små Git-commits, slik at endringer kan forstås og tidligere resultater
kan gjenskapes.

Kjør kontrollene etter endringer i beregninger eller databehandling:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Se også [kodegjennomgangen](docs/REVIEW_2025.md) og
[metoden for systemtilstandsanalysen](docs/METODE.md).
