# Pinnacle – bare referanse for edge

Pinnacle inngår i **Fetch latest odds** og backend-overvåkingen. Prisene brukes
bare som sammenligningsgrunnlag for de andre bookmakerne. Pinnacle finnes ikke
i registeret over spilldestinasjoner og kan ikke valideres som en `TargetQuote`.
Den vises i tilkoblingsoversikten som **Edge reference only · delayed guest feed**.

## Datakilde og dekning

Adapteren bruker samme offentlige gjestefeeder som
[Pinnacles fotballside](https://www.pinnacle.com/en/soccer):

- `https://www.pinnacle.com/config/app.json` – offentlig klientnøkkel.
- `https://guest.api.arcadia.pinnacle.com/0.1/sports/29/matchups?withSpecials=false`
- `https://guest.api.arcadia.pinnacle.com/0.1/sports/29/markets/straight?primaryOnly=true&withSpecials=false`

Ingen konto, brukerpassord eller privat API-nøkkel kreves. Endepunktene ble
verifisert mot nettsidens offentlige JavaScript og reelle JSON-svar 29. september
2026. Dette er et nettsted-API som kan endres.

Kommende ordinære fotballkamper med fulltid 1X2 importeres (opptil 180 dager).
Kun åpne primærmarkeder med alle tre utfall godtas. Live, delperioder,
hjørnespark, kort, underkamper/spesialer, handicap og totals utelates.
American odds konverteres til desimalodds.

Live-test 29. september 2026: **2 172 priser fra 724 kamper i 120 ligaer**.
Dette er dekningen i gjestefeeden, ikke en garanti for hele Pinnacles tilbud.

## Forsinkelse og edge

Gjestesvarene annonserte rundt 15 minutters cache (`max-age` omtrent 900
sekunder). Pinnacle skal derfor ikke presenteres som en sanntidsfeed.
Adapteren bevarer en konservativ kildealder fra HTTP `Date` og `Age`, og avviser
svar eldre enn **30 minutter**. Dette tilsvarer appens eksisterende grense for
eksterne sammenligningspriser; øvrige direkte bookmakerpriser beholder fem minutter.
En ny henting fornyer ikke alderen til et mellomlagret svar.

Bare komplette treveis markeder med entydig match på normaliserte lagnavn og
nøyaktig kampstart brukes. Marginen fjernes gjennom den eksisterende analysen.
Pinnacle teller som én av minst tre andre bookmakerfamilier. Direkte Pinnacle
og eventuell lagret Pinnacle/Pinnacle Sports-feed teller ikke dobbelt.
En anbefalings utløp tar hensyn til kildealderen til Pinnacle-referansen.

## Drift

Ved kontroll 30. september 2026 videresendte konfigurasjonsadressen til
`https://www.pinnacle.it/` med HTTP 301 fra testtilkoblingen. Dermed kunne
adapteren ikke hente den offentlige klientnøkkelen. Appen viser nå denne
videresendingen med vertsnavn og HTTP-status, og skiller den fra nettverksfeil
og tidsavbrudd. En regional HTML-side kan ikke brukes som JSON-konfigurasjon.

Start backend på nytt etter kodeoppdateringen. **Fetch latest odds** inkluderer
Pinnacle automatisk, med samme pause på 60 sekunder etter hver fullførte runde.

```sh
curl --fail-with-body -X POST http://127.0.0.1:8000/api/pinnacle/refresh
curl --fail-with-body http://127.0.0.1:8000/api/pinnacle/odds
```

API-svaret har `reference_only: true`, opprinnelig observasjonstid, `stale`,
dekning og hentestatus. Hentingen har 65 sekunders samlet tidsgrense.
Ved feil beholdes forrige snapshot og opprinnelig alder; vellykket henting
 erstatter det atomisk. Ingen fallback til betalt Odds API blir startet.
