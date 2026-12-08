# Arkiverte analyser

- `legacy/` inneholder den historiske ENTSO-E-prototypen, som allerede var
  utfaset. Kjør fra prosjektroten med
  `python archive/legacy/analyse_entsoe.py` hvis prototypen skal undersøkes.
- `system_state_afrr_2026/` inneholder den alternative systemtilstandsfiguren
  med aFRR opp, dens uketabell og produsentskriptet. Kjør fra prosjektroten
  med `python -m archive.system_state_afrr_2026.run`. Den leser den aktive
  NO2-uketabellen med systemforhold og de eksisterende timefilene.

Beholdt på opprinnelige stier er de to Markov-grenene, alle opprinnelige
filer under `Data/`, rapporteksportene og de delte tabellene. Eldre
figurvarianter der rapportreferansen er usikker er også beholdt.
