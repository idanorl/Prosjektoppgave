# Kraftanalyse: NO2, last og reservekapasitet

For prosjektoppgaven, se [Gjenskape rapportresultatene](docs/REPORT_RESULTS.md).
Der står kjørerekkefølgen, hvilke datauttak som trengs, og hvilken eksport
som hører til hver figur og tabell. Utforskende materiale som er flyttet
ut av hovedarbeidsflyten, ligger i [archive](archive/README.md).

DE-LU day-ahead fra 2024 til siste avsluttede leveringsdøgn kan hentes med
`python analyse_2025.py germany-day-ahead`. Original time-/kvartersoppløsning
beholdes i separate snapshots, uten figurer eller analyse. Se
[tysk day-ahead og QA](docs/GERMANY_DATA.md).

Den nye timeanalysen sammenligner last og reservekapasitet i 2024–2025.
Den tidligere ukeanalysen for 2025 er beholdt. Begge kjøres fra `analyse_2025.py`.
Analysen er retrospektiv: korrelasjon dokumenterer ikke årsakssammenheng.

## Kun datainnhenting: 2026 hittil i år

`python analyse_2025.py collect-reserves --year 2026` henter NO2 day-ahead-pris
og mFRR/aFRR CM Up/Down pris og kapasitet, uten figurer eller analyser.
Sluttgrensen er starten på inneværende døgn i Europe/Oslo. Hver ny kjøring
lager et eget snapshot; faktisk dekning og siste komplette døgn rapporteres
separat for hver variabel. Data er ikke nødvendigvis komplette.

Gjenbygg uten nettverk med
`python analyse_2025.py collect-reserves --year 2026 --offline --snapshot <ID>`.
Snapshot-ID skrives ved starten av nettkjøringen. Uten `--offline` kan samme
ID brukes for å fortsette en avbrutt kjøring med dens opprinnelige datogrenser.
Se [innhenting og QA for delår](docs/RESERVE_DATA_COLLECTION.md).

## Ny timeanalyse: last og reservekapasitet

```powershell
.\.venv\Scripts\python.exe analyse_2025.py hourly
# Gjenskap fra nedlastede råuttak uten nettverk:
.\.venv\Scripts\python.exe analyse_2025.py hourly --offline
```

Dette henter actual load og day-ahead load forecast for NO2 og Norge,
NO2 day-ahead-pris, og mFRR/aFRR-kapasitet opp/ned fra ENTSO-E.
Statnetts lokale eksporter brukes til kontroll og for FCR-N D-1 og D-2.
Vind, ukentlig tilsig og aktiveringsenergi inngår ikke i den nye timeanalysen.

Én timetabell lagres i `Data/processed/hourly_2024_2025/`.
Møtefigurer (PNG og PDF) og kvalitetstabeller lagres i
`outputs/hourly_2024_2025/`. Bruk `figures/meeting/` til møtet, og
`figures/supplementary/` for øvrige produkter. Den brede procurement-value-figuren
er bevart som `figures/04_monthly_procurement_value_no_share.png/.pdf`, uten 50 %-linjer.
Forecast error–pris-figuren avventer avklaring av kildeavvik.
Nye ENTSO-E-råuttak ligger separat i
`Data/raw/entsoe_hourly_2024_2025/`. Eksisterende råfiler og gamle ukesresultater
overskrives ikke. Lukk Statnett-eksportene i Excel før kjøring hvis Excel låser dem.

`--download-only` stopper etter uttak, `--build-only` etter timetabellen.
`--producer-share 0.50` angir en illustrativ andel av kapasiteten, ikke Lyses
faktiske markedsandel eller overskudd. Standard er 50 %.
Se [timeanalysens dataordbok og metode](docs/HOURLY_ANALYSIS.md) før tolkning.

## Tidligere ukeanalyse for 2025

Bruk prosjektets Python-miljø. Kjør kommandoene fra prosjektroten:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-analysis.txt
.\.venv\Scripts\python.exe analyse_2025.py --help
.\.venv\Scripts\python.exe analyse_2025.py download
.\.venv\Scripts\python.exe analyse_2025.py analyse
```

`download` henter døgnmarkedspris, faktisk vind og vindprognose fra ENTSO-E.
API-nøkkelen leses fra `ENTSOE_API_KEY` i miljøet eller prosjektets `.env`.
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
| `kraftanalyse/hourly_data.py` | Ny timetabell for last/reservekapasitet 2024–2025 og kildekontroller |
| `kraftanalyse/reserve_capacity.py` | Kapasitetsuttak A81 fra ENTSO-E, uten aktiveringsenergi |
| `kraftanalyse/hourly_plots.py` | Fem møtefigurer, timekorrelasjoner og pris × volum |
| `kraftanalyse/fetch.py` | Felles API-kall, nye forsøk og mellomlager |
| `kraftanalyse/intervals.py` | Tolkning av intervaller, enheter og tidsvekting |
| `configs/no2_2025.json` | ENTSO-E-produkter og periode for årsanalysen |
| `scripts/diagnose_entsoe.py` | Valgfritt diagnoseverktøy; ikke del av normal kjøring |
| `Data/raw/` | Kildedata som skal bevares |
| `Data/interim/` | Normaliserte ENTSO-E-intervaller |
| `Data/processed/` | Bearbeidede time- og ukedata |
| `outputs/review_2025/` | Figurer, analysetabeller og kvalitetsrapporter |
| `tests/` | Tester med syntetiske data uten nettverk |
| `archive/legacy/` | Historisk prototype, utenfor hovedarbeidsflyten |

De viktigste figurene er `2025_weekly_overview.png` og
`2025_correlations.png`; begge lagres også som PDF.
Se [dataordboken](docs/DATA_DICTIONARY_2025.md) for enheter og analysevalg.

## Omfang

`analyse_2025.py` er felles inngang for flere datauttak og timeanalysen. `hourly` kjører den nye
last-/kapasitetsanalysen. For den gamle ukeanalysen henter `download`
ENTSO-E-data, og `analyse` behandler Statnett/NVE og lager ukefigurene.
Den tidligere systemtilstandsarbeidsflyten er fjernet; historikken ligger i Git.
Den historiske prototypen ligger i `archive/legacy/`.

`2025_weekly_overview.png/.pdf` viser ukesmiddel av reservepris,
day-ahead-pris og vind, samt nyttbart tilsig i GWh per uke.
`2025_correlations.png/.pdf` viser tre paneler i én rad: day-ahead-pris,
tilsig og faktisk vind mot ukesmiddel av reservepris. Hvert punkt er én uke.
Panelene har en enkel trendlinje og viser n, Pearson r og Spearman ρ.
Ukeendringer vises ikke i hovedfiguren. Beregninger i CSV-tabellene er beholdt.

`scripts/diagnose_entsoe.py` er bare for særskilt feilsøking: den sender
nettverksforespørsler og skriver en diagnoserapport. Den trengs ikke for analyse.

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

Se også [den historiske kodegjennomgangen](docs/REVIEW_2025.md).
Dataordboken beskriver den aktive analysen; eldre metodenotater er historikk.
