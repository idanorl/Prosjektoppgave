# NO2 – systemtilstand og scenarioanalyse

Periode: 2025-09-06 til 2026-09-06 (sluttdato eksklusiv). Oppløsning: 15min.
Scenario-/treningsperiode slutter 2026-05-19 12:00:00+02:00. Senere observasjoner brukes i sammenligningene.

## Start med figurene

- [Datakvalitet](figures/00_data_quality.png)
- [Last og prognosefeil](figures/01_load.png)
- [Landbasert vind og prognosefeil](figures/01_wind.png)
- [Systemtilstand og fysisk flyt](figures/02_system_state.png)
- [Betingede fordelinger](figures/03_conditional_distributions.png)

## Datagrunnlag

| Variabel | Tilgjengelig | Mangler |
|---|---:|---:|
| load_actual_MW | 35040/35040 | 0.00 % |
| load_forecast_MW | 35040/35040 | 0.00 % |
| wind_actual_MW | 35039/35040 | 0.00 % |
| wind_forecast_MW | 35040/35040 | 0.00 % |
| da_price_EUR_MWh | 35040/35040 | 0.00 % |
| flow_NO_2_DK_1_MW | 35040/35040 | 0.00 % |
| flow_DK_1_NO_2_MW | 35040/35040 | 0.00 % |

## Prognosefeil

Alle feil er faktisk minus prognose. Vind gjelder B19 (landbasert vind).

- load: MAE 128.6 MW, WAPE 2.98 %, bias +14.1 MW; n=35040.
- wind: MAE 84.0 MW, WAPE 17.87 %, bias -39.6 MW; n=35039.

## Dekning av scenarioer i testperioden

- `load_forecast_MW`: færre enn to grupper med tilstrekkelig data. Ingen meningsfull høy/lav-sammenligning i denne testperioden.
En ettårsserie kan gi vinterdominert trening og sommerdominert test. For mer robuste sesongsammenligninger: utvid perioden og bruk flere kronologiske testvinduer.

## Tolkning og avgrensning

- Fordelingene gjelder **Døgnmarkedspris (EUR/MWh)**.
- Punkt og intervall viser median og 10.–90. persentil, ikke usikkerheten til estimert median.
- Gruppeforskjeller kan skyldes sesong, klokkeslett og andre forhold; de dokumenterer ikke årsak.
- Nettoimport gjelder bare valgte forbindelser. Full NO2-nettoimport krever alle seks forbindelser.
- Net-load-feil bruker last og landvind; den er en proxy og ikke faktisk systemubalanse.
- Historiske actual-/forecast-data kan være revidert; publiseringsvintager ved markedsbeslutningen er ikke sikret.
- Samlet MW-effekt aggregeres med tidsvekting. MWh-aktivering summeres. Manglende data blir ikke null.
- Reserveprodukt er ikke importert.
- Reserve-/magasinimport er testet med syntetiske testdata, men må også kildevalideres med ditt faktiske produkt.

**Ingen reservepriser er importert.** Døgnmarkedspris brukes til å demonstrere scenarioarbeidsflyten. Dette er ikke evidens om reservepriser.

**Magasinfylling mangler.** Sesongjusterte magasinscenarioer krever en validert prosentserie og minst tre tidligere år per ISO-uke. ENTSO-E lagret energi (MWh) er et separat produkt.

## Hull i mottatte tidsserier

- `wind_actual_MW`: 1 manglende analyseintervaller; lengste hull 0.25 timer.
## Kilder og metode

- [ENTSO-E Manual of Procedures](https://www.entsoe.eu/data/transparency-platform/mop/)
- [entsoe-py](https://github.com/EnergieID/entsoe-py)
- Se `docs/METODE.md` i prosjektroten for fortegn, temporal aggregering og modellbegrensninger.