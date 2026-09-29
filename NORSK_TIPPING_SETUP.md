# Norsk Tipping – direkte Oddsen-data

Integrasjonen er live-testet 28. september 2026: 78 HUB-priser fra 26 kommende fotballkamper. Den leser samme offentlige JSON-tjeneste som Oddsen-nettsiden. Ingen innlogging, token, nettleser eller ny avhengighet kreves.

## Bruk

Start backend på nytt for å opprette tabellene, og trykk **Fetch latest odds**. Norsk Tipping hentes sammen med de andre kildene. **Scan saved odds** bruker kun lagrede data.

Bare Norsk Tipping, uten Odds API-credits:

```sh
curl --fail-with-body -X POST http://127.0.0.1:8000/api/norsk_tipping/refresh
```

Lagrede priser, ferskhet og hentestatus: `GET /api/norsk_tipping/odds`.

## Dekning

- Fotballkamper i dagskupongen for de neste 14 dagene (inkludert i dag), beregnet i Europe/Oslo.
- Bare kommende kamper og åpne fulltid HUB-markeder (hjemme/uavgjort/borte).
- Hele markedet avvises hvis ett utfall mangler, er suspendert eller har ugyldig odds. Kamp- og markedsidentitet må stemme.
- API-ets brøkodds konverteres til desimalodds med `1 + currentpriceup/currentpricedown`.
- Sidevis henting følger `_TOKEN_`-markøren, med 35 kamper per side og maksimalt ti sider per dag. Ved overskredet grense, feil på en side eller gjentatte kamper avvises hele hentingen fremfor å lagre et ufullstendig uttrekk.
- Ingen livekamper, handicap, over/under eller andre idretter i denne adapteren.

Kilden er `POST https://www.norsk-tipping.no/sport/oddsen/sportsbook/services/content/get`, med innholdstype `eventListBySportTypeDay`. Forespørselen leser kampdata og plasserer ikke spill. Det er et nettsted-API som kan endres, ikke en garantert ekstern feed.

## Analyse og feil

Priser lagres selv om referansekampen ikke finnes ennå. Hver skanning matcher på lag og nøyaktig kampstart. Samme krav til referansebookmakere, marked, edge, innsats og ferskhet gjelder som for Reddice og Marathonbet. Norske lagnavn uten et kjent engelsk alias kan bli stående uten treff; ingen uklar navnematching gjøres.

Det må gå minst ett minutt mellom hentinger. Samlet tidsgrense er 120 sekunder. Ved feil beholdes tidligere odds med opprinnelig tidspunkt og synlig hentefeil. En vellykket henting erstatter forrige Norsk Tipping-uttrekk. Feil i denne kilden hindrer ikke analyse av de andre.

Utvidet henting bruker opptil tre samtidige dagskuponger, 35 kamper per side og maksimalt 100 sider per dag. En bekreftet `CONTENT_NOT_FOUND` for første side betyr at dagen ikke har publisert kupong; øvrige feil avbryter hele uttrekket og beholder tidligere odds. Samlet tidsgrense er 120 sekunder. Antall odds varierer med tilbudet.
