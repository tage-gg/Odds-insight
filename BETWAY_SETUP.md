# Betway

Betway vises sammen med de andre bookmakerne. **Fetch latest odds** starter
felles overvåking, som også henter Betway hver runde (60 sekunders pause mellom
rundene). Ingen innlogging, API-nøkkel eller nettleser kreves. Systemets `curl`
må være installert, slik som for Marathonbet. Start backend på nytt etter oppdateringen.

## Datakilde og dekning

Adapteren henter `https://betway.com/g/en/sports/cat/soccer/all` og leser
ligalisten fra `allTabData.sections`. Hver oppført liga hentes deretter fra
`/g/en/sports/grp/soccer/{land-eller-region}/{liga}`. Kampdata leses fra
nettsidens innebygde Next.js-data i `matchEmos` (events, markets, outcomes og
scoreboards). JavaScript kjøres ikke. Svarene overføres komprimert, og åtte ligaer hentes samtidig, med en samlet
tidsgrense på fire minutter. Monitorens 60-sekunders pause begynner etter runden.

Bare kommende, åpne fotballkamper med vanlig `win-draw-win` og tre aktive
utfall godtas. Livekamper, outright, suspenderte markeder, feilaktige ID-koblinger,
ufullstendige priser og kampanjer som 1Up/2Up/injury-time protection utelates.
Lag og hjemme/borte kobles via scoreboard og utfallsidentiteter. Priser leses
fra `oddsDecimal` uten avrunding, og kampstart fra `startsAt` med tidssone.
Samme kamp i flere ligaoversikter telles én gang, med et komplett øyeblikksbilde.

Live-test 28. september 2026 gikk gjennom 136 ligaer og ga **1 068 odds fra
356 kamper i 71 ligaer**, på omtrent 56 sekunder før hastighetsforbedringen.
Live-test 29. september med komprimering og åtte samtidige forespørsler ga
**1 086 odds fra 362 kamper på 14,1 sekunder**. Tiden og antallet varierer med tilbudet
og nettverksforholdene. Alle ligaer oppdages og hentes på nytt i hver runde; odds caches ikke mellom rundene.
All er her alle oppførte fotballigaer; integrasjonen inkluderer fortsatt bare
kommende standard fulltid 1X2, som resten av den automatiske analysen.

## Lagring og analyse

- `POST /api/betway/refresh`: hent et nytt øyeblikksbilde (minst 60 sekunder mellom forsøk).
- `GET /api/betway/odds`: lagrede odds, dekning, ferskhet og hentestatus.
- Et vellykket bilde erstatter det gamle atomisk. Hvis én ligahenting feiler, eller ved tomt/ukjent
  datagrunnlag beholdes gamle odds med opprinnelig tidspunkt og utløpstid.
- Prisene utløper etter fem minutter og sammenlignes med minst tre andre
  bookmakerfamilier. Betway inngår ikke i sin egen referanse. Kampmatching,
  edge og innsatsberegning følger samme regler som de andre bookmakerne.
- Feil vises i monitoren. Lenken fra et Betway-forslag går til sportsforsiden.

## Verifikasjon

Ved kontroll 30. september 2026 svarte All-adressen med HTTP 404, selv om
fotballsiden fortsatt lenket dit. Forsiden og fotballsiden svarte med HTTP 200.
Appen viser nå HTTP-status og om feilen gjelder All-siden eller en ligaside.
Denne kildefeilen må løses før en komplett ligaoppdatering kan lykkes; gamle
priser beholder sitt opprinnelige tidspunkt og blir ikke gjort ferske igjen.

`.venv/bin/python -m unittest backend.tests.test_betway -v` tester et opptak av
offentlige kampdata, normalisering, feiltilfeller, lagring, ratebegrensning,
felles analyse og utløp. Testene bruker isolert database og gjør ingen nettverkskall.
