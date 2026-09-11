# Kodegjennomgang av 2025-analysen

Gjennomført 10. september 2026. Omfang: nye scripts 01–06, avhengigheter,
felles innhenting, de lokale NVE-/Statnett-filene og kobling av kildene.

## Viktigste funn

| Prioritet | Funn i den opprinnelige koden | Konsekvens | Tiltak |
|---|---|---|---|
| Høy | pandas 3.0.0 sammen med openpyxl 3.1.3 | Excel-innlesing feiler i et miljø installert fra kravfilen. Feilen er gjenskapt. | Kravfil oppdatert til openpyxl 3.1.5. |
| Høy | Nye ENTSO-E-serier har lokal tid, mens cache leses som UTC | Ved gjenopptak kan `concat` gi en vanlig objektindeks, hvor `tz_convert` ikke finnes. | Råklient, eksplisitte UTC-intervaller og felles aggregering. |
| Høy | HTTP-feil fører direkte til `SystemExit(1)` | Én midlertidig serverfeil stopper innhentingen. Mindre bolker løser ikke dette i seg selv. | Begrensede nye forsøk for nettverk/429/500/502/503/504, per-bolk-status og gjenbruk av rådata. |
| Middels | Pandas-klienten inkluderer sluttid og legger til ekstra døgn i forespørselen | Testforespørselen 1.–8. januar returnerte 169 timer, ikke 168. Klienten gjorde to underliggende forespørsler. | Bruk råklientens eksakte forespørselsperiode og `[start, end)`. |
| Middels | Cache-navn bruker dato uten time | Grenser påvirket av sommertid og endret bolkstørrelse er vanskeligere å etterprøve. | UTC-dato og klokkeslett i råfilnavn og metadata. |
| Middels | Statnett-prosessering forkaster sluttid uten kontroll | Andre leveranseblokker kan behandles feil som enkelttimer. | Kontroller begge endepunkter, timegrenser, varighet, duplikater og tall før reindeksering. |
| Middels | NVE-prosesseringen mangler enheter og ukegrenser | Risiko for å blande GWh/uke, MW og hydrologiske tilstander, eller feil ved årsskifte. | `_gwh`-navn, validerte ISO-uker og lokale mandag–mandag-grenser uttrykt i UTC. |
| Middels | Ukentlig tilsig kan kopieres ut på timeaksen og korreleres som timer | Én NVE-observasjon telles mange ganger. Dette gir falsk presisjon. | Egen uketabell med fullstendige kalenderuker og minst 95 % timedekning. |
| Lav | Relative filstier avhenger av arbeidsmappen; scripts kjører ved import | Ulik oppførsel i terminal, IDE og tester. | Små scriptinnganger med `main` og prosjektrot fra `__file__`. |

Kontrollkoden ligger i `kraftanalyse/process_local_sources_2025.py`, nedlastingsinngangen i
`kraftanalyse/download_entsoe_2025.py`, og sammenligningen i
`kraftanalyse/analyse_correlations_2025.py`. Etter oppryddingen brukes analyse_2025.py som felles inngang; se README for navneoversikt.

## Hva forklarer ENTSO-E-stoppet?

Den opprinnelige **HTTP-stoppfeilen ble ikke gjenskapt**. Med nøkkelen fra
prosjektet lyktes både Pandas-klient og råklient for første 7-dagersperiode.
Resultatet er lagret i `outputs/review_2025/entsoe_diagnostic.json`, uten nøkkel.
Vi kan derfor ikke slå fast at servergrense, token eller bolkstørrelse var den
konkrete årsaken til brukerens tidligere stopp uten den opprinnelige feilmeldingen.

Derimot er cache/live-tidssoneblandingen, den inklusive sluttgrensen og manglende
HTTP-retry konkrete kodeproblemer. Den nye innhentingen har fullført **hele 2025**
for døgnmarkedspris, faktisk landbasert vind og vindprognose: 8 760 timemidler
per serie. Original XML, oppløsning og enheter beholdes før aggregering.

API-et og biblioteket har også en dokumentert historikk med grenser på antall
prisinstanser; ikke anta at én generell årsforespørsel alltid kan pagineres.
[Bibliotekets problemrapport](https://github.com/EnergieID/entsoe-py/issues/481).
Dette er bakgrunnsinformasjon, ikke bevis på feilen i akkurat denne kjøringen.

## Kontroller av brukerens data

- **Statnett:** 8 736 timer med NO2 Up, ingen dupliserte starttider, alle leveranseperioder er én time. Hele 6. november 2025 i norsk tid mangler. Det er 168 timer med null innkjøpt volum. Høyeste timepris er 2 465,66 EUR/MW. Prisene er beholdt, også nuller og ekstremverdier.
- **NVE:** alle 52 ukene for 2025 finnes. Nyttbart tilsig, hydrologisk balanse og magasinavvik har ingen manglende verdier i disse radene. Ukegrenser tolkes eksplisitt som ISO-uker; dette er en analysekonvensjon som bør bekreftes mot eksportens definisjon.
- **ENTSO-E:** alle 8 760 timemidler for de tre nye seriene. Vind gjelder landbasert vind, B19, i NO2, og er ikke vindhastighet eller samlet nordisk vind.
- **Felles ukeanalyse:** 50 uker. Første ISO-uke overlapper 2024 og utelates fordi prisdataene bare dekker 2025. Siste kalenderdager i 2025 tilhører ISO-uke 1 i 2026 og utelates. Uken med det manglende Statnett-døgnet har for lav dekning.

Statnett-prisen beholder kildeenheten EUR/MW for den observerte timesperioden.
Den er en kapasitetspris, ikke en aktiveringspris i EUR/MWh. Kolonnekommentaren
i råfilen nevner mFRR Opp/aFRR Ned; analysen velger utelukkende NO2 Up.

NVE beskriver nyttbart tilsig som energi i vannet som tilføres i løpet av uka,
mens hydrologisk balanse er et avvik i lagret vann/snø/mark-/grunnvann.
NVE dokumenterer også revisjoner i HBV-baserte data; valgt produksjons-/magasinbasert
tilsig er en egen serie. [NVE: definisjoner og revisjoner](https://www.nve.no/energi/analyser-og-statistikk/hydrologiske-data-til-kraftsituasjonsrapporten/).
[NVEs ukeoversikt viser tilsig i GWh](https://www.nve.no/media/18804/2025_35_kraftsituasjonen.pdf).
Publiseringstid finnes ikke i Excel-filen, så tilsiget brukes retrospektivt.

## Første resultater

Korrelasjon mot ukesmiddel av mFRR CM opp-pris:

| Variabel | Antall uker | Pearson | Spearman |
|---|---:|---:|---:|
| Døgnmarkedspris | 50 | 0,44 | 0,25 |
| Nyttbart tilsig | 50 | −0,34 | −0,30 |
| Faktisk landbasert vind | 50 | −0,14 | −0,09 |

Når vi bruker uke-til-uke-endringer, blir Pearson omtrent 0,58 for
døgnmarkedspris, −0,14 for tilsig og −0,28 for vind (48 par). Differanser
beregnes på den komplette ukeaksen før manglende par fjernes, slik at ingen
endring regnes over et uoppdaget hull.

Dette er deskriptive sammenhenger i ett år. Det er ikke testet statistisk
signifikans under tidsavhengighet og ikke etablert noen årsakssammenheng.
Forskjellen mellom Pearson og Spearman, og mellom nivå og endring, er grunn
til videre undersøkelse fremfor en sterk konklusjon.

Det er også beregnet sensitiviteter med forrige ukes driver, ukemedian av
reserveprisen og bare timer med positivt innkjøpt volum. Se `correlations.csv`.

## Videre implementering, i prioritert rekkefølge

1. **Avklar Statnett-hullet og de største pristoppene.** Last ned 6. november på nytt fra kilden hvis mulig. Kontroller toppobservasjonene i `largest_reserve_prices.csv`. Ikke fjern store priser automatisk.
2. **Bruk riktig informasjonssett for kapasitetsmarkedet.** Skill realisert vind fra prognoser som var kjent ved bud-/klareringstidspunktet for mFRR CM. Døgnmarkedspris og vindfeil kan være ukjent ved dette tidspunktet. Den historiske analysen her er ex post.
3. **Behold to analysenivåer.** Ukenivå for tilsig, og time-/døgnnivå for priser og vind. Bruk ikke gjentatt uketilsig som 8 760 uavhengige observasjoner.
4. **Se på kalender og markedsregimer.** Gjenta sammenligningen med sesong/klokkeslett og kjente produktendringer markert. Ett år gir for lite data til mange frie sesongparametere i en ukemodell.
5. **Bruk en liten forhåndsdefinert modell.** Begynn med pris og én eller to systemvariabler. Sammenlign mot en enkel referanse med kronologisk validering. Bruk rullerende testvinduer og blokkbootstrap/HAC hvis du senere skal kvantifisere usikkerhet. Ikke søk gjennom mange etterslep og rapporter bare den største korrelasjonen.
6. **Utvid til flere år når 2025 er kvalitetssikret.** Behold databrudd, oppløsningsendringer og revisjonsdatoer. Korriger ikke år med ulik definisjon ved bare å slå dem sammen.

## Kjøring og verifikasjon

```powershell
.\.venv\Scripts\python.exe analyse_2025.py download --product day-ahead --offline
.\.venv\Scripts\python.exe analyse_2025.py download --product wind --offline
.\.venv\Scripts\python.exe analyse_2025.py analyse
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Fjern `--offline` for nye API-uttak. Skriptene finner prosjektroten selv.
Det lokale `.venv`-miljøet er satt opp med de oppgitte pakkene. Systemkommandoen
`py` pekte på Python 2.7 i denne terminalen, så bruk riktig prosjektinterpreter
i VS Code fremfor å anta at `py` eller `python` peker på samme miljø.

**21 tester består.** Nye tester dekker blant annet Statnett-duplikater og
varigheter, ekte nuller versus hull, NVE-uker, 167-/169-timers uker, deluker,
differanser over hull og retry ved midlertidige HTTP-feil. Årsnedlasting,
lokal prosessering og figurproduksjon er kjørt med virkelige data. Begge
ferdige PNG-figurene er visuelt kontrollert.

NVE-råfilen gir en ufarlig advarsel om manglende standardstil ved Excel-lesing.
Dette påvirker ikke de kontrollerte dataverdiene; råfilen er ikke omskrevet.

## Opprydding 11. september 2026

Hovedinngangen er nå `analyse_2025.py`; tidligere filnavn er kartlagt i README.
Statnett-/NVE-behandling inngår i analysekommandoen, mens diagnostikk er
valgfri. Den separate systemtilstandsanalysen og prototypen er tydelig skilt ut.
Funksjonsbeskrivelser og en dataordbok forklarer tidsakse, enheter og metodevalg.

Etter oppryddingen består 23 tester. Lokal årsanalysen er kjørt på nytt;
alle fem eksisterende CSV-analysetabeller er byteidentiske med før kjøringen.
Ingen metodeendring er gjort i denne oppryddingen.
