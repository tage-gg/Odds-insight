# Polymarket

Polymarket er koblet til **Fetch latest odds**, backend-overvåking og felles analyse.
Ingen API-nøkkel, innlogging eller nettleser kreves.

Adapteren oppdager kamper via det offentlige Gamma-API-et, `GET /events/keyset`, med
`tag_slug=soccer`, `active=true` og `closed=false`. Den følger `next_cursor`
til siste side, også når en side er kort. Vanlig offset-paginering stopper ved
API-ets offset-grense og brukes derfor ikke.

## Dekning og priser

- Kommende fotballkamper, opptil 180 dager frem, fulltid 1X2 (90 minutter + tillegg).
- Bare komplette hjemme/uavgjort/borte-markeder med åpne Yes-kontrakter.
- Lagplassering, liga og kampstart leses fra strukturerte felt. Live, avsluttede,
  suspenderte, ufullstendige og ukjente markeder utelates.
- Aktuelle kjøpspriser hentes separat fra CLOB `POST /books`, i grupper på 100
  Yes-kontrakter med maksimalt fire samtidige forespørsler. Laveste ask med positivt
  tilgjengelig volum brukes, uavhengig av rekkefølgen i ordreboken.
  Gamma `bestAsk`, `outcomePrices` og siste handel brukes ikke som prisfallback.
- Desimalodds beregnes som `1 / (p + r * p * (1 - p))`, der `p` er kjøpsprisen
  og `r` er markedets publiserte takergebyr. Markeder uten gebyr bruker `1 / p`.
  Ukjente gebyrmodeller utelates. Prisen er et øyeblikksbilde, ikke en bekreftet
  ordre; dybde for en bestemt innsats, slippage, gebyravrunding og minimumsordre
  beregnes ikke.
- Prisferskhet måles fra observasjonen av CLOB-svaret, med kontroll av HTTP
  `Date`/`Age`. Gamma `updatedAt` beskriver metadataoppdatering og bestemmer ikke
  hvor lenge en nyhentet ordrebokpris kan brukes. Alle tre utfall får det eldste
  observasjonstidspunktet i gruppen. Prisene utløper fortsatt etter fem minutter.
- Tomme eller manglende ordrebøker utelater hele kampens 1X2-gruppe. Ved
  nettverksfeil eller ugyldige ordreboksvar avvises hele hentingen og tidligere
  snapshot beholdes med opprinnelig alder.
- Polymarket bruker felles kampmatching, minst tre andre referansefamilier og de
  eksisterende edgefiltrene. Den teller ikke som referanse for seg selv.
- Oppgjørsregler ved avlysning/utsettelse kan avvike fra tradisjonelle bookmakere.

Live-test 29. september 2026: **1 980 priser fra 660 kamper i 56 ligaer**,
omtrent 18 sekunder. Dekningen varierer; dette er ikke alle markeder på nettsiden.
Handicap, over/under, delperioder, futures og props importeres ikke.

## Endepunkter

Start backend på nytt etter kodeoppdateringen for å laste adapteren og opprette
tabellene. **Fetch latest odds** inkluderer deretter Polymarket automatisk.

```sh
curl --fail-with-body -X POST http://127.0.0.1:8000/api/polymarket/refresh
curl --fail-with-body http://127.0.0.1:8000/api/polymarket/odds
```

Det må gå minst ett minutt mellom hentinger. En vellykket henting erstatter
uttrekket atomisk. Nettverksfeil, ugyldig paginering eller ingen gyldige priser
beholder tidligere odds med opprinnelige tidspunkt og synlig hentefeil.
Hentingen har 180 sekunders samlet tidsgrense og maksimalt 100 sider.

Kilder: [Gamma-paginering](https://docs.polymarket.com/api-reference/events/list-events-keyset-pagination)
[CLOB-ordrebøker](https://docs.polymarket.com/api-reference/market-data/get-order-books-request-body)
og [Polymarkets gebyrberegning](https://docs.polymarket.com/trading/fees).
