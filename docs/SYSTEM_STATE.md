# Valgfri systemtilstands- og scenarioanalyse

Dette er en separat analyse med andre spørsmål og en annen standardperiode enn 2025-analysen.
Kommandoene kjøres fra prosjektroten.

Start med `analyse_system_state.py`. Det bygger én felles tabell med last, landbasert
vind, prognosefeil, døgnmarkedspris og fysisk flyt. Alle figurer bruker denne
tabellen. Den tidligere `legacy/analyse_entsoe.py` fungerer fortsatt som før.

```powershell
python -m pip install -r requirements-analysis.txt
python analyse_system_state.py
```

Etter første nedlasting kan du lage analysen uten nettverk:

```powershell
python analyse_system_state.py --offline
```

Innstillingene står i [configs/no2.json](../configs/no2.json). Standardperioden er
6. september 2025–5. september 2026. `end` er eksklusiv. Endre `start` for å
hente 2–5 år. Første 70 % brukes til å definere scenarioer; siste 30 % brukes
til sammenligning. Lengre perioder bør fortsatt kontrolleres for markeds- og databrudd.

API-nøkkelen leses fra `ENTSOE_API_KEY`, med den eksisterende konstanten i
`Test_entsoe.py` som reserve. Den kopieres ikke til nye kodefiler eller metadata.

## Hvor finner jeg resultatene?

Åpne `outputs/NO_2_2025-09-06_2026-09-06_1h/rapport.md`.

| Fil/mappe | Innhold |
|---|---|
| `figures/00_data_quality.png` | Månedlig datadekning |
| `figures/01_load.png` | Last, prognose, feilfordeling og døgnprofil |
| `figures/01_wind.png` | Samme analyse for landbasert vind |
| `figures/02_system_state.png` | Last/vind, fysisk nettoflyt og døgnmarkedspris |
| `figures/03_conditional_distributions.png` | Fordelinger ved høy/lav vind, last og ulike flytretninger |
| `tables/forecast_metrics.csv` | MAE, RMSE, WAPE og bias |
| `tables/download_manifest.json` | Kilde, periode, status og sporbarhet per uttak |
| `tables/data_catalog.csv` | Enheter, geografisk scope, oppløsning og transformasjon |
| `Data/processed/<kjøring>/system_state.csv` | Felles datasett med UTC-tidsakse |

Figurene lagres også som PDF. Scenariofiguren bruker døgnmarkedspris til du
importerer et reserveprodukt; den utgir seg ikke for å analysere reservepriser.

## Struktur

```text
analyse_system_state.py              # én kommando for hele analysen
configs/no2.json             # periode, variabler og forbindelser
kraftanalyse/
    config.py               # datakatalog og innstillinger
    fetch.py                # API, caching og metadata
    intervals.py            # XML-intervaller, enheter og tidsvekting
    process.py              # felles datasett, datakvalitet og feilmål
    features.py             # fortegn, nettoflyt og scenarioer
    external.py             # validerte reserve-/magasinimporter
    analysis.py             # betingede fordelinger og baseline
    plots.py                # figurer
    pipeline.py             # setter sammen arbeidsflyten
Data/
    raw/entsoe/             # første originale XML-snapshot + metadata
    interim/                # normaliserte intervaller i opprinnelig oppløsning
    processed/              # felles analysetabell og scenarioetiketter
outputs/                    # rapport, figurer og tabeller per kjøring
templates/                  # tomme CSV-maler; inneholder ingen markedsdata
tests/                      # syntetiske metodetester uten nettverk
docs/METODE.md              # definisjoner, antakelser og videre utvidelser
```

## Flere datatyper

Legg til navn i `products` i konfigurasjonen:

- `solar_actual`, `solar_forecast`: solproduksjon og prognose.
- `hydro_reservoir`, `hydro_river`, `hydro_pumped`: separate vannkrafttyper.
- `gas`, `nuclear`: utvalgte produksjonstyper; ikke total termisk produksjon.
- `scheduled`: dagen-før-planlagt flyt i begge retninger på valgte forbindelser.
- `capacity`: publisert dagen-før-overføringskapasitet, dersom API-et tilbyr serien.
- `reservoir`: ENTSO-E ukentlig lagret energi i MWh, separat tabell.

Dette er valgfrie hentere, ikke en garanti om tilgjengelighet. Manglende
produkter blir synlige i manifest/dekningsrapport. Valgfrie API-produkter er
ikke alle validert med historiske NO2-data i denne piloten.

For alle NO2-forbindelser, sett `borders` til
`["DK_1", "NO_1", "NO_5", "DE_LU", "NL", "GB"]`. Samlet nettoimport
beregnes bare når alle seks er valgt, og bare på intervaller med full dekning.

## Reserveprodukt og magasinfylling

Fyll en kopi av [reservemalen](../templates/reserve.csv) med **ett** produkt,
én retning og ett mål. Se enheter og felt i [metoden](../docs/METODE.md).

```powershell
python analyse_system_state.py --offline --reserve Data/external/afrr_up_price.csv
```

Da analyseres dette produktets betingede fordelinger, og en enkel kronologisk
baseline kjøres mot en konstant referanse. Standardkjøringen henter ikke et
vilkårlig reserveprodukt: produkt, prisdefinisjon og kilde må være eksplisitte.

For magasinfylling, bruk [magasinmalen](../templates/reservoir.csv):

```powershell
python analyse_system_state.py --offline --reservoir Data/external/no2_reservoir.csv
```

Du kan kombinere begge flagg. Prosenter og lagret energi i MWh blandes ikke.
Kjøringer med eksterne filer får egne mapper med innholdshash i navnet, slik
at ulike reserveprodukter og dataversjoner ikke overskriver hverandre.
Sesongnormal krever minst tre historiske observasjoner per ISO-uke, kjent
før analyseperioden. Publiseringstid styrer når verdien blir tilgjengelig.

## Kvartersanalyse og modellscenarioer

```powershell
python analyse_system_state.py --offline --freq 15min
python analyse_system_state.py --offline --model Data/external/lyse_scenarios.csv
```

Kvartersanalysen bruker bare kilder med kvartér eller finere grunnoppløsning.
Timeverdier blir ikke gjort om til kunstige kvartersobservasjoner. Modellfilen
følger [modellmalen](../templates/model_scenarios.csv), med én sammenhengende
timeserie per `scenario_id`. Historisk lærte terskler brukes uendret, og
resultatene lagres separat i `model_scenario_comparison.csv`. Modellen og
historikken slås ikke sammen til én observasjonsserie.

## Kontroller

```powershell
python -m unittest discover -s tests -v
```

Testene kontrollerer blant annet tidsvekting, MWh-summering, manglende data,
sommertid, fortegn, publiseringsforsinkelse og at testperioden ikke påvirker
treningsparametrene. De laster ikke ned data.
