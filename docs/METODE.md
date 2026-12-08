# Metode og datakontrakter

## Avgrensning

Dette er en NO2-pilot for observerbar systemtilstand, ikke en ferdig modell
for reserveprisdannelse. Først valideres last, landvind og én forbindelse.
Valgfrie kilder kan kobles til samme arbeidsflyt. Produksjonsutfall, faktiske
værmålinger, NVE-nedlasting og direkte Statnett-reservehenting er ikke
implementert som automatiske kilder her. CSV-inngangene gjør kilde og produkt
eksplisitt uten å anta at ulike datasett er sammenlignbare.

## Fortegn og geografi

| Variabel | Definisjon | Tolkning |
|---|---|---|
| `load_error_MW` | faktisk last − prognose | positiv: mer last enn forventet |
| `wind_error_MW` | faktisk landvind − prognose | negativ: mindre landvind enn forventet |
| `abs_*_error_MW` | absolutt feil | feilens størrelse |
| `net_load_error_onshore_MW` | lastfeil − landvindfeil | positiv: økt behov relativt til disse to prognosene |
| `net_import_DK_1_MW` | DK1 → NO2 minus NO2 → DK1 | positiv: nettoimport på forbindelsen |
| `net_import_selected_borders_MW` | sum av valgte forbindelser | delsum, ikke automatisk områdets nettoimport |
| `net_import_MW` | sum av alle seks NO2-forbindelser | krever full dekning i begge retninger |
| `residual_load_onshore_MW` | last − landvind | inkluderer ikke all fornybar produksjon |

Den gamle `archive/legacy/analyse_entsoe.py` har prognose minus faktisk. Den nye pakken bruker
konsekvent faktisk minus prognose. Sammenlign derfor ikke bias mellom de to
uten å bytte fortegn. MW er effekt; MW ganger timer gir MWh.

## Tid og rådata

Alle råintervaller og sammenkoblinger bruker UTC. Lokal tid brukes bare til
kalendervariabler og visning. Døgn rundt sommertid har derfor 23 eller 25 timer.
`start` er inklusiv, `end` eksklusiv. Oppløsningen skal velges etter spørsmålet.

XML-data lagres uendret ved første vellykkede uttak, med SHA256, nedlastingstid,
forespørselsparametere uten nøkkel og måleenhet. ENTSO-E kan revidere data;
snapshot-datoen betyr ikke at dette var verdien tilgjengelig dagen før levering.
Noen lastrådata gjenbrukes fra den tidligere komplette kvarters-CSV-cachen.
Disse merkes `legacy_csv`, med eksplisitt opplysning om at XML ikke finnes.

XML-kurvetype A01 gir ett punkt per oppgitt intervall. A03 beskriver et
konstant trinn frem til neste punkt. Å utvide A03 innen det eksplisitte trinnet
er dekoding av formatet, ikke imputering av et hull. Uventet kurvetype,
enhet, produksjonstype eller overlapp avvises. For produksjon velges generert
effekt; pumpeforbruk tas ikke med som positiv produksjon.

MW og priser aggregeres med tidsvekt. Et analyseintervall beholdes bare ved
100 % gyldig tidsdekning. MWh-aktiveringsenergi summeres. Opprinnelige
timeverdier brukes ikke som kvartersobservasjoner. Ukentlige magasinmengder
forblir ukentlige. Døgnkurver krever minst 90 % dekning av dagens intervaller.

Feil/manglende svar logges per forespørsel. Manglende serier er ikke null.
Et råuttak overskrives ikke. `no_matching_data` beholdes også som metadata;
for en senere revisjonsundersøkelse må man bruke en separat snapshot-mappe
eller bevisst flytte den aktuelle cachen til et arkiv før ny henting.

## Scenarioer og baseline

Den første konfigurerte andelen av tidsaksen (standard 70 %) brukes til å lære
nedre og øvre tertil. Resterende periode brukes til betingede fordelinger.
Terskler fryses og lagres i JSON. Grupper som mangler observasjoner vises ikke
som null, og grupper med for få timer skjules i figuren. Viste 10.–90.
persentiler er spredning i observerte verdier, ikke konfidensintervaller.

Tre baseliner sammenlignes hvis ett reserveprodukt er importert:

1. Konstant lik medianen i treningsperioden.
2. Ridge med tilgjengelige dagen-før-prognoser, DA-pris, magasinavvik og kalender.
3. Samme modell, også med absolutte prognosefeil og realisert flyt.

Alle evalueres på samme komplette testobservasjoner. Skalering og koeffisienter
lærer bare fra treningsdata; ingen tilfeldig splitting og ingen tuning på test.
Disse er retrospektive forklaringsmodeller: selv «forventet» tilstand er ikke
garantert kjent ved et reserveprodukts tidligere innkjøpstidspunkt. Ex-post-feil
kan aldri brukes som sanntidskjente prediktorer for tidligere beslutninger.
Metoden mangler kausal identifikasjon, usikkerhetsestimering med tidsavhengighet,
markedsskiftkontroll og rullerende flerårig validering. Den er en baseline.

## Reservefil

CSV skal ha `start,end,area,product,direction,stage,metric,unit,value,source`.
Tid skal ha `Z` eller eksplisitt offset, eksempel `2026-01-01T00:00:00Z`.
Intervaller må være uten konflikt/overlapp. Filen beskriver ett produkt/marked,
én retning, ett mål, én enhet og én kilde. `area` må være `NO_2`.

| Feltkombinasjon | Tillatte enheter | Aggregering |
|---|---|---|
| capacity / price | EUR/MW/h, NOK/MW/h | tidsvektet gjennomsnitt |
| capacity / volume | MW | tidsvektet gjennomsnitt |
| activation / price | EUR/MWh, NOK/MWh | tidsvektet, ikke volumvektet |
| activation / energy | MWh | sum |

Produkter: FCR-N, FCR-D, aFRR, mFRR, mFRR-D. Retning: up/down/symmetric.
Kapasitetspriser gjelder den oppgitte leveranseblokken og er allerede omregnet
til pris per MW per time av dataleverandøren. Ingen automatisk konvertering av
valuta eller ukes-/blokksummer. Ubalansepris skal ikke importeres under et
reserveprodukt. Pris ved null aktivering kan være udefinert; ikke sett den til null.

## Magasinfil

`observed_at,available_at,area,filling_pct,source`, én observasjon per ISO-uke.
Bruk samme geografiske definisjon over tid. Verdier skal være prosent 0–100,
ikke energi i MWh. `available_at` må være faktisk publiseringstid eller en
konservativ dokumentert tilgjengelighetstid, aldri oppdiktet sanntidskunnskap.

Historisk normal er gjennomsnitt/std per ISO-uke fra data publisert før
analyseperiodens start, med minst tre år per uke og positiv standardavvik.
Avvik = (fylling − ukemiddel) / ukestandardavvik. Uke 53 får ingen verdi uten
tilstrekkelig historikk. Det er bedre med manglende avvik enn falsk normal.

Sammenkobling velger siste publiserte verdi, maksimalt syv dager siden
publisering og maksimalt 14 dager siden observasjon. Ingen bakoverfylling.
ENTSO-E-produktet `reservoir` lagres separat som MWh, fordi det ikke automatisk
kan fortelle oss fyllingsgrad eller tidspunktet verdien først ble kjent.

## Modellscenarioer

Bruk én sammenhengende timeserie per `scenario_id` og de samme enhetene,
fortegnene og NO2-geografien som historikken. Historiske scenario-terskler
gjenbrukes. Modellresultater merkes `source=model`, med egne fordelinger per
scenario. En valgfri `reserve_target` må beskrive samme produkt/enhet som den
historiske sammenligningen; verifiser dette før faglig tolkning. Det gjøres
ingen blanding av simulert og observert reservepris i treningsdataene.

## Kildedefinisjoner

- [ENTSO-E Transparency Platform](https://www.entsoe.eu/data/transparency-platform/)
- [Manual of Procedures](https://www.entsoe.eu/data/transparency-platform/mop/)
- [Datakategorier for produksjon](https://transparencyplatform.zendesk.com/hc/en-us/sections/16648254344980-Generation)
- [Betydningen av manglende/ikke forventede data](https://transparencyplatform.zendesk.com/hc/en-us/articles/10026217471892-What-is-the-meaning-behind-N-A-N-E-and-values-in-the-data-view)
- [entsoe-py – klientgrensesnitt](https://github.com/EnergieID/entsoe-py)

Kildene brukes til datadefinisjoner og innhenting. Prosjektets statistiske
valg og scenario-terskler er metodevalg i denne koden, ikke ENTSO-E-standarder.
