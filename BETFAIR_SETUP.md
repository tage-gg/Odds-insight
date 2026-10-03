# Betfair Exchange som referansekilde

Betfair inngår i edge-beregningen på samme måte som Pinnacle, og kan aldri
velges som bookmaker i recommendations eller gjennom manuell target-import.
Den vises som «Reference only» i kildeoversikten.

## Lokal tilgang

Legg disse verdiene i `backend/.env` (ikke i Git eller chat):

```dotenv
BETFAIR_APP_KEY=din_live_appnokkel
BETFAIR_SESSION_TOKEN=din_gyldige_sesjon
```

Du trenger en Betfair-konto med godkjent API-/streamtilgang og en **Live
Application Key**. En forsinket utviklernøkkel gir ikke sanntidsreferanser.
Hent appnøkkel og autentisert sesjon gjennom Betfairs offisielle utvikleroppsett:
[API-tilgang](https://developer.betfair.com/exchange-api/) og
[Stream-tilgang](https://support.developer.betfair.com/hc/en-us/articles/115003887871-How-do-I-get-access-to-the-Stream-API).
Adapteren bruker en eksisterende sesjon; den logger ikke inn eller fornyer
sesjonen automatisk. Ved utløpt sesjon må tokenet oppdateres og backend startes
på nytt. Ingen ordreabonnementer eller spillplassering brukes.

Start backend på nytt, og trykk **Fetch latest odds**. Betfair-strømmen kjører
uavhengig av de andre kildenes 60-sekunders intervall. **Stop monitoring** og
backend-avslutning lukker forbindelsen. Kjør én backend-worker.

## Dekning og priser

- Kommende fotballkamper: fulltid `MATCH_ODDS` (1X2), neste sju dager.
- Opptil de 1000 nærmeste markedene fra `listMarketCatalogue`; dette er en
  uttrykkelig dekningsgrense, ikke en komplett oversikt over alle ligaer.
- Katalogen fornyes hvert femte minutt med ny forbindelse og komplett bilde.
- Beste tilgjengelige back-pris med positiv tilgjengelig størrelse fra
  `EX_BEST_OFFERS`, uten virtuelle priser. Ikke siste omsatte odds eller lay-priser.
- Rå desimalodds **før kommisjon**, brukt som markedsreferanse i eksisterende
  de-vigging. Ingen kontospesifikk kommisjon eller innsatskapasitet beregnes.
- Alle tre aktive utfall må ha priser. Ukjent lagmapping, live, suspenderte,
  lukkede og ufullstendige markeder holdes utenfor.

Forbindelsen bruker verifisert TLS til `stream-api.betfair.com:443` med
CRLF-avgrenset JSON, ikke WebSocket. Prisendringer samles i maksimalt ett sekund
(`conflateMs=1000`) før de skrives som ett atomisk databasebilde. Frontend
viser nye beregninger ved sin eksisterende femsekunders oppdatering.
Serverens heartbeat bekrefter uendrede markeder. Referanser utløper etter
30 sekunder uten bekreftelse. Ved brudd fjernes Betfair-referansene straks,
og strømmen kobler opp på nytt med økende ventetid (maksimalt 60 sekunder).
Hvert nytt abonnement starter fra et nytt bilde, uten gjenbruk av gamle deltas.

## Endepunkter

- `GET /api/betfair/odds`: lagrede priser, ferskhet og strømstatus; ingen nøkler.
- `POST /api/betfair/refresh`: starter strømmen idempotent. Returnerer status
  straks; første bilde kommer asynkront.
- `POST /api/betfair/stop`: lukker strømmen og fjerner referanseprisene.

Manglende tilgang vises i kildeoversikten og hindrer ikke øvrige bookmakere.
API-, katalog- og streamfeil returnerer generiske meldinger uten tokens.

## Verifikasjon

Automatiserte tester dekker katalogmapping, autentiseringsprotokoll, bilde/delta,
heartbeat, uttrekking av priser, suspensjon/live, tilkoblingsbrudd, utløp,
familiededuplisering og referansebruk uten recommendations-destinasjon.
Live-forbindelsen er ikke verifisert uten brukerens API-tilgang.

[Protokoll og eksempelklienter](https://github.com/betfair/stream-api-sample-code)
