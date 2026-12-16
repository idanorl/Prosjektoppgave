# Dataordbok og analysevalg for NO2/2025

## Kjøring

Fra prosjektroten i det virtuelle miljøet henter
`python analyse_2025.py download` døgnmarkedspris, faktisk vind og
vindprognose. Bruk `--product day-ahead` eller `--product wind` for et
deluttak. `--offline` bygger timefiler fra lokale råuttak. Bruk samme
`--chunk-days` som ved nedlasting for å finne de samme deluttakene.
Ved ufullstendig dekning får timefilene suffikset `_partial.csv`, og
kommandoen gir avslutningskode 2.

`python analyse_2025.py analyse` bruker lokale data. Den leser
`Data/raw/statnett/OtherReserves-mFRR-CM-2025.csv` og arket `Export` i
`Data/raw/nve/hydrologiske_data.xlsx`. Den skriver bearbeidede filer i
`Data/processed/` og analyseresultater i `outputs/review_2025/`.

Tidsstempler i CSV-filer er UTC. Kalenderår, måneder og uker tolkes i
Europe/Oslo. Sluttgrenser er eksklusive. Manglende observasjoner er NaN,
ikke null; reelle nuller og pristopper beholdes.

| Kolonne | Betydning | Enhet/oppløsning | Kilde |
|---|---|---|---|
| `mfrr_up_price_eur_mw` | Kapasitetspris for mFRR CM opp | EUR/MW for kildefilens timeperiode | Statnett, NO2 Up |
| `mfrr_up_volume_mw` | Innkjøpt reservekapasitet | MW, time | Statnett |
| `da_price_EUR_MWh` | Døgnmarkedspris | EUR/MWh, tidsvektet timeverdi | ENTSO-E A44 |
| `wind_actual_MW` | Faktisk landbasert vindproduksjon | MW, tidsvektet timeverdi | ENTSO-E A75, B19 |
| `wind_forecast_MW` | Dagen-før-prognose for landbasert vind | MW, tidsvektet timeverdi | ENTSO-E A69, B19 |
| `wind_error_MW` | Faktisk vind minus prognose; positiv betyr underprognose | MW, time | Beregnet |
| `useful_inflow_gwh` | Nyttbart tilsig fra produksjons-/magasinstatistikk | GWh over uken | NVE |
| `hydrological_balance_gwh` | Hydrologisk balanse; tilstand, ikke uketilførsel | GWh, ukentlig | NVE |
| `reservoir_deviation_gwh` | Magasinavvik; ikke fyllingsgrad i prosent | GWh, ukentlig | NVE |
| `week_start_utc`, `week_end_utc` | Ukegrenser, ikke publiseringstid | UTC | ISO-ukekonvensjon |

## Fra timer til uker

Priser og vind blir aritmetiske ukemidler av timeverdier. NVEs tilsig beholdes
som én ukesenergi og kopieres ikke til kunstige timeobservasjoner. Bare hele
kalenderuker innenfor 2025 brukes, med minst 95 % dekning for hver timeserie.
Sommertidsuker har 167 eller 169 forventede timer. Dekningen står i
`weekly_coverage.csv`. NVE-eksportens ukegrenser må fortsatt bekreftes mot
ISO-antakelsen; publiseringstid er ikke kjent.

## Korrelasjoner

`correlations.csv` inneholder antall gyldige ukepar (`n_weeks`), Pearson
(lineær samvariasjon) og Spearman (samvariasjon i rang). Minst tre par og
variasjon i begge variabler kreves. Hver sammenligning bruker sine gyldige
par, så antallet kan variere mellom variabler.

| `transformation` | Sammenligning |
|---|---|
| `level` | Ukentlig forklaringsvariabel mot ukesmiddel av reservepris |
| `consecutive_week_change` | Endring fra forrige kalenderuke i begge serier |
| `driver_previous_week` | Forrige ukes forklaringsvariabel mot denne ukes reservepris |
| `reserve_weekly_median` | Forklaringsvariabel mot ukemedian av reservepris |
| `positive_procured_volume` | Forklaringsvariabel mot middelpris kun i timer med positivt reservevolum |

Den siste varianten er ikke volumvektet. Differanser og etterslep beregnes
før manglende par fjernes, slik at hull ikke blir hoppet over. Alle fem
varianter finnes i CSV-tabellen, men bare nivå vises i korrelasjonsfiguren.

## Figurer

`2025_weekly_overview.png/.pdf` viser fire tidsserier på ukenivå:
mFRR CM Up-pris, day-ahead-pris, nyttbart tilsig og faktisk landbasert vind.

`2025_correlations.png/.pdf` viser én rad med tre spredningsplott:
day-ahead-pris, tilsig og faktisk vind mot ukesmiddel av mFRR CM Up-pris.
Hvert punkt er én kalenderuke. Panelene viser n, Pearson r og Spearman ρ
og har samme y-akseområde. En enkel lineær trendlinje viser retning på
samvariasjonen; den er ikke en kausal modell. Ukeendringer vises ikke.

Resultatene er deskriptive. Det er ikke beregnet p-verdier eller
konfidensintervaller som håndterer tidsavhengighet. Realisert vind og tilsig
kan ha vært ukjent ved reserveauksjonen; sammenheng er ikke en dokumentert
prognoseevne eller årsakseffekt.
