# Last og reservekapasitet: NO2, 2024–2025

## Kjøring og ansvar

Kjør `python analyse_2025.py hourly` i prosjektets virtuelle miljø. Legg til
`--offline` for å bruke nedlastede råuttak uten nettverk. Konfigurasjonen er
`configs/hourly_2024_2025.json`. API-nøkkelen leses bare fra miljø/.env.

- `kraftanalyse/hourly_data.py`: innhenting, Statnett-lesing, timetabell og kvalitetskontroll.
- `kraftanalyse/reserve_capacity.py`: ENTSO-E A81 ZIP/XML for kapasitet.
- `kraftanalyse/hourly_plots.py`: enkle beregninger og fem figurtyper.
- `kraftanalyse/fetch.py` og `intervals.py`: eksisterende nedlasting og tidsvekting.

Ingen vind, NVE-tilsig, activation energy, ProdRisk-modell eller ny avansert
statistisk metode inngår. Den gamle ukeanalysen kjøres fortsatt med `analyse`.

## Kildene

| Variabel | Hovedkilde | Geografi og produkt |
|---|---|---|
| Actual total load | ENTSO-E A65, A16 | NO2 og Norge, separate uttak |
| Day-ahead load forecast | ENTSO-E A65, A01 | Samme to geografier og leveransetimer |
| Day-ahead electricity price | ENTSO-E | NO2, EUR/MWh |
| mFRR CM Up / Down | ENTSO-E A81, B95, A47, A01-kontrakt | NO2, kapasitet, retningene atskilt |
| aFRR CM Up / Down | ENTSO-E A81, B95, A51, A01-kontrakt | NO2, kapasitet, retningene atskilt |
| FCR-N D-1 / D-2 | Statnett PrimaryReserves-eksporter | NO2, symmetrisk reserve, to auksjoner |
| Produksjon/forbruk | Statnett ProductionConsumption | Nasjonal kontrollserie, ikke NO2 |

NO2-domenet er `10YNO-2--------T`; Norge er `10YNO-0--------C`.
XML-domene og måleenheter kontrolleres før lastseriene brukes. Kapasitetsparseren
kontrollerer dokumenttype, prosess, domene, kontraktstype, valuta og retning.
Den godtar bare bekreftede timeprodukter. Ikke tolk A01-kontrakt (daglig
anskaffelse) som daglig leveranseoppløsning: leveransen leses fra XML `resolution`.

Statnett-priser og volumer kontrolleres mot ENTSO-E på overlappende timer.
Hvis en hel mFRR/aFRR-serie mangler i ENTSO-E, brukes Statnett-serien. Hull i en
ellers tilgjengelig ENTSO-E-serie fylles ikke fra en annen kilde.

ENTSO-E FCR/A52 lastes ned som kontrollmateriale. Uttaket identifiserer ikke
D-1/D-2 like tydelig som Statnett-filene og blandes derfor ikke med dem.
Statnetts FCR-D-kolonner er beholdt i en kontrollfil, men eksporten merker ikke
retningen. De inngår ikke i hovedfigurene før produkt/retning er avklart.
FFR, mFRR-D og sesongavtaler er heller ikke representert. Figurene dekker dermed
de seks avklarte produkt-/auksjonsseriene, ikke alle norske reservekostnader.

Statnetts ProductionConsumption-filer mangler enhet i kolonneoverskriften.
Portalen oppgir timeenergi i MWh, numerisk lik middel-MW for én time. Definisjon
og tidsstempelkonvensjon er ikke sertifisert som identiske med ENTSO-E. Derfor
lagres de separat og sammenlignes ved oppgitt tidspunkt, uten automatisk
forskyvning eller utfylling av hovedserien.

## Én rad per leveransetime

Hovedfil: `Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv`.

- Perioden er 1. januar 2024 kl. 00:00 til 1. januar 2026 kl. 00:00, Europe/Oslo,
  med sluttidspunkt eksklusivt: 8 784 + 8 760 = 17 544 timer.
- `time_utc` er unik intervallstart; intervallet slutter én time senere.
- `time_local`, `year`, `month`, `day`, `hour` gjelder Europe/Oslo. Ved høstens
  klokkeomstilling har to ulike UTC-timer samme lokale klokkeslett, men ulikt UTC-avvik.
- `da_price_no2_eur_mwh`: timevektet døgnmarkedspris, EUR/MWh.
- `load_actual_{no2,no}_mw`, `load_forecast_{no2,no}_mw`: faktisk/prognosert last, MW.
- `load_error_{no2,no}_mw`: actual minus forecast, MW.
- `load_abs_error_{no2,no}_mw`: absoluttverdien av samme realiserte feil.
- `{mfrr_up,mfrr_down,afrr_up,afrr_down,fcr_n_d1,fcr_n_d2}_price_eur_mw`:
  kapasitetspris per MW for én leveransetime.
- De tilsvarende `_volume_mw`-kolonnene er innkjøpt effektkapasitet i MW.

Kortere intervaller tidsvektes til time bare hvis hele timen er dekket.
Grovere observasjoner spres ikke til oppdiktede timer. A03 er et eksplisitt
trinnprodukt: verdien gjelder til neste oppgitte posisjon, innenfor perioden.
Dette er tolkning av kildens intervaller, ikke interpolering over manglende data.
NaN forblir NaN; ekte null beholdes. Identiske duplikater kan fjernes;
motstridende/overlappende observasjoner avvises, ikke summeres vilkårlig.
Ved flere kapasitetsklareringer med ulike verdier for samme time/retning
utelates akkurat disse nøklene, mens resten av API-bolken beholdes. Alle
konfliktverdier lagres i manifestet. Seneste klarering antas ikke automatisk
å erstatte en annen auksjon. Eksempel i uttaket: mFRR 5. juni 2025.

## Figurer til veileder

Alle ligger i `outputs/hourly_2024_2025/figures/`, både PNG og PDF:

1. `01_reserve_price_and_load_2025`: seks produkter, timepris og faktisk norsk last.
   To akser med ulike enheter; visuell likhet er ikke i seg selv korrelasjon.
2. `02_load_price_scatter_2025`: hvert produkt mot norsk og NO2-last, separat.
   Ett punkt per gyldig time, enkel trendlinje, Pearson r, Spearman rho og n.
3. `03_capacity_2024_vs_2025`: timepris og timevolum. Årene legges på samme
   måned/dag-akse bare for visning; beregningene bruker ekte UTC-tidspunkter.
4. `04_monthly_procurement_value`: observerte månedsbeløp per produkt/auksjon,
   2024 mot 2025. Skravering betyr under 95 % parvis dekning; kryss betyr ingen
   pris/volumpar. Prikkede linjer viser den konfigurerte illustrative andelen.
5. `05_load_forecast_and_error_2025`: faktisk/prognosert last og realisert feil,
   både NO2 og Norge. Bias er gjennomsnittlig signert feil; MAE er gjennomsnittlig absoluttfeil.

Korrelasjoner for 2024 og 2025 beregnes hver for seg og lagres i tabell. Tabellen
omfatter last, forecast, signert/absolutt forecast error og day-ahead-pris mot
både kapasitetspris og volum. Det lages ikke en ekstra stor figurpakke av disse.
Konstante eller for korte serier får ingen definert korrelasjon.

## Markedsverdi og viktige begrensninger

For timeproduktene er det observerte bruttoanslaget
`value_hour_EUR = price_EUR_per_MW_per_hour × volume_MW × 1 hour`.
Eksportene forkorter prisetiketten til EUR/MW. Vilkårene nedenfor dokumenterer
timeleveransen. Beregn først produktet i hver time og summer deretter; ikke
multipliser månedens middelpris med middelvolum.

Beløpet er et anslag for innkjøpt kapasitet til rapportert pris, før avkortninger,
ekstra pay-as-bid-kjøp, særavtaler, driftskostnader og alternativkostnader.
Det er ikke faktisk produsentoverskudd eller en revidert Statnett-kostnad.
FCR D-1/D-2 behandles separat; API-FCR legges ikke på toppen og dobbelttelles.
Ingen valutakonvertering brukes: alle inkluderte priser er EUR.

`producer_share` er 0.50 som standard. Scenarioet er samme andel av hvert
observert timevolum til rapportert pris. Det modellerer verken porteføljens
fysiske muligheter, markedspåvirkning eller Lyses faktiske markedsandel.

Måneder/år med hull vises som observerte summer, aldri oppskalerte årsanslag.
mFRR CM starter først i februar 2024. En årsammenligning er derfor ikke en
like-for-like-sammenligning av to komplette, identiske markedsår.
Dynamisk mFRR CM-dimensjonering startet ved klarering 12. februar 2025.
Overgangen til 15-minutters mFRR EAM 4. mars 2025 gjelder aktiveringsmarkedet
og innebærer ikke at CM-prisene kan oppfinnes som 15-minutters observasjoner.

Forecast-feil er retrospektive. API-uttakene dokumenterer ikke nødvendigvis den
første prognoseversjonen som var tilgjengelig ved kapasitetsauksjonen.
`createdDateTime` og nedlastingstid er ikke bevis på denne prognosevintagen.
Korrelasjonene justerer ikke for sesong, autokorrelasjon eller markedsendringer;
de beskriver samvariasjon og kan ikke dokumentere årsak eller prisprognoseevne.

## Kontroller og sporbarhet

`outputs/hourly_2024_2025/tables/` inneholder:

- `download_manifest.json`: uttaksstatus, forespørsler, råfilreferanser og dokumentmetadata.
- `statnett_source_inventory.json`: lokale filhash-er, perioder, enheter, mangler og duplikatnøkler.
- `column_sources.json`: hovedkilde, enhet og transformasjon per datakolonne.
- `hourly_coverage.csv`: forventede/gyldige/manglende timer, dekning og første/siste gyldige time.
- `source_comparison.csv`: parvis avvik mellom ENTSO-E og Statnett, separat per år.
- `monthly_procurement_value.csv`, `annual_comparison.csv`: observerte beløp og dekning.
- `correlations_hourly.csv`: r, rho og n per variabelpar og år.
- `load_forecast_errors.csv`, `no2_share_of_national_load.csv`: feil og NO2-andel.

NO2-andel beregnes som summen av NO2-last delt på summen av nasjonal last,
bare over samme gyldige timer. Dette er ikke et gjennomsnitt av timevise andeler.
Mellomfiler ligger i `Data/interim/hourly_2024_2025/`.
Manglende cache, nettverks-/valideringsfeil gir avslutningskode 2. En vellykket
HTTP-innhenting er ikke det samme som full datadekning: les dekningsrapporten.

## Primærkilder for definisjoner

- [ENTSO-E: amount and prices of reserves under contract](https://transparencyplatform.zendesk.com/hc/en-us/articles/12826309684756-Amount-and-Prices-Paid-of-Balancing-Reserves-Under-Contract-17-1-B-C).
- [Statnett mFRR CM-vilkår fra februar 2024, avsnitt 3.2](https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/systemansvaret/retningslinjer---historikk/systemansvaret---vedlegg-til-retningslinjer-for-fos--9---vilkar-for-kapasitetsmarkedet-for-mfrr-11.02.2024.pdf).
- [Statnett aFRR-vilkår fra januar 2024, timepris og MW](https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/systemansvaret/retningslinjer---historikk/systemansvaret---vedlegg-til-retningslinjer-for-fos--9---vilkar-for-afrr-fra-01.01.2024.pdf).
- [Statnett FCR-vilkår fra januar 2024, avsnitt 6.4](https://www.statnett.no/globalassets/for-aktorer-i-kraftsystemet/systemansvaret/retningslinjer---historikk/tidligere-vedlegg-til-retningslinjer-for-fos--9---vilkar-for-fcr-01.01.2024-30.06.2024.pdf).
- [Statnett: tidligere vilkårsversjoner, inklusive 2025](https://www.statnett.no/for-aktorer-i-kraftbransjen/systemansvaret/retningslinjer-for-systemansvaret/retningslinjer-og-veiledere---tidligere-versjoner/).
- [Statnett: dynamisk reserveinnkjøp fra klarering 12. februar 2025](https://www.statnett.no/for-aktorer-i-kraftbransjen/nyhetsarkiv/statnett-vil-igangsette-prosess-for-dynamisk-reserveinnkjop-i-mfrr-kapasitetsmarkedet-fra-12.-februar/).
- [Statnett: produksjon og forbruk](https://www.statnett.no/for-aktorer-i-kraftbransjen/tall-og-data-fra-kraftsystemet/).
