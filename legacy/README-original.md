# Odds Insight

A full-stack web application for analysing football betting markets and identifying potential value based on bookmaker consensus.

Odds Insight was built as a personal development project to explore full-stack development, API integration, data processing and probability-based analysis.

> **Note:** This application provides odds analysis. Bets must be placed separately with your bookmaker; it does not place bets or connect to betting accounts.

## Overview

Odds Insight collects decimal odds from multiple bookmakers and converts them into implied probabilities.

Because bookmaker odds include a margin, the application removes this margin ("de-vigging") before combining prices from multiple bookmakers into a market consensus.

The application then uses this data to:

- Estimate consensus probabilities
- Calculate fair odds
- Find the best available bookmaker price
- Estimate potential value ("edge")
- Measure agreement between bookmakers

The goal is to turn raw bookmaker data into structured and understandable market analysis.

## Tech Stack

### Backend

- Python
- FastAPI
- SQLite
- REST API
- External football odds API integration

### Frontend

- React
- TypeScript
- Vite
- Responsive web interface

### Development

- Git / GitHub
- Environment-based configuration
- CSV import
- Local persistent storage

## Key Features

### Funded-Bookmaker Review Workflow

**Fetch latest odds** starts a backend monitor that fetches RedDice, Marathonbet,
BetInAsia BLACK, Norsk Tipping and Coolbet directly. Each round is followed by a 60-second
pause; the frontend reloads results every five seconds. **Stop monitoring** stops
it. Closing the page does not stop monitoring while the backend remains running;
restarting the backend requires starting monitoring again. Run one backend worker.

The frontend never requests The Odds API. Existing fresh Odds API data can serve
as an optional backend comparison source, but its prices never become shortlist
selections. No automated task refreshes that paid source. Its existing backend
refresh endpoint remains available for deliberate reference updates only.

Matches are discovered from bookmaker snapshots, including matches absent from
The Odds API. Edge uses de-vigged comparison prices from at least three other
bookmaker families, excluding the target itself. Complete direct 1X2 markets can
provide those references. Positive edges up to 20% are shown; larger discrepancies
and anomalous reference markets remain excluded. Small suggested stakes no longer
hide an otherwise qualifying positive edge. Direct prices expire after five
minutes; cached external reference data after thirty minutes.

**Coolbet now starts its own background browser automatically**, but the live
test in this environment still reaches Coolbet's access-control page. See [COOLBET_SETUP.md](COOLBET_SETUP.md).
The source reports errors and never falls back to paid target prices. BLACK still requires a valid local session token. Without BLACK or cached
reference coverage, three public sources alone cannot supply three *other*
references for a target. See [DIRECT_DATA_SETUP.md](DIRECT_DATA_SETUP.md) for the
current workflow and [BETTING_SETUP.md](BETTING_SETUP.md) for legacy adapter details.

Bookmaker links open for manual placement. No bets are submitted by this app.

### Market Analysis

Odds from multiple bookmakers are converted into implied probabilities and adjusted to remove the bookmaker margin.

The adjusted probabilities are combined to create a market consensus for each outcome.

From this, Odds Insight calculates:

- Consensus probability
- Fair odds
- Best available odds
- Estimated edge
- Bookmaker agreement

This makes it possible to compare an offered price with the wider market rather than relying on a single bookmaker.

### Real Odds Integration

The backend can fetch current football odds through an external odds API.

Multiple competitions are supported, including:

- Premier League
- La Liga
- Serie A
- Bundesliga
- Ligue 1
- Eliteserien
- Champions League
- Europa League

The competitions used by the application can be configured through environment variables.

API credentials are stored locally and are not included in this repository.

### CSV Import

The application also supports importing bookmaker odds from CSV files. Used as testing tool.

Example:

```csv
fixture_id,league,kickoff,home_team,away_team,bookmaker,home_odds,draw_odds,away_odds
ars-che-1,Premier League,2026-08-15T16:30:00Z,Arsenal,Chelsea,Bookmaker A,1.90,3.80,4.20
```

Sample data is available in the `sample-data/` directory.

## Project Structure

```text
odds-insight/
├── backend/                  # FastAPI backend and analysis logic
├── frontend/                 # React + TypeScript frontend
├── sample-data/              # Example data for testing
├── start-backend.command     # macOS backend launcher
├── start-frontend.command    # macOS frontend launcher
├── .gitignore
└── README.md
```

## Running the Project

### Requirements

- Python 3.11+
- Node.js 20+
- npm

## Running the Project

### Requirements

- Python 3.11+
- Node.js 20+
- npm

### 1. Start the Backend

On macOS, run:

```bash
./start-backend.command
```

The script automatically creates a Python virtual environment if needed, installs the required dependencies and starts the FastAPI development server.

The backend is available at:

```text
http://localhost:8000
```

Interactive API documentation:

```text
http://localhost:8000/docs
```

### 2. Start the Frontend

Open a second terminal and run:

```bash
./start-frontend.command
```

The script installs the required frontend dependencies and starts the Vite development server.

The application is available at:

```text
http://localhost:5173
```

## Configuration

API keys and other environment-specific configuration are stored in `.env` files and are intentionally excluded from Git.

An `.env.example` file can be used to document the required configuration without exposing real credentials.

The application is designed primarily to run locally.

## What I Learned

Building Odds Insight gave me practical experience with:

- Building REST APIs with FastAPI
- Developing a frontend with React and TypeScript
- Connecting frontend and backend applications
- Integrating third-party APIs
- Processing and transforming external data
- Working with probability and odds calculations
- Persistent data storage with SQLite
- CSV parsing and data importing
- Environment variables and API key management
- Git and GitHub workflows
- Designing and developing a full-stack application from an initial idea

## Disclaimer

Odds Insight is intended for software development, data analysis and educational purposes.

The calculated probabilities are estimates derived from market prices. An estimated positive edge does not guarantee a profitable outcome, and the application does not place real-money bets.

## Backend Checks

From the project root, run:

```bash
backend/.venv/bin/python -m unittest discover -s backend/tests -v
```

These checks use an isolated temporary database and mocked provider responses.

## RedDice i den eksisterende analysen

RedDice vises i samme shortlist og samme kort som Coolbet. «Fetch latest odds» forsøker både Odds API og RedDice; feil i én kilde hindrer ikke analyse av tilgjengelige lagrede priser. «Scan saved odds» bruker begge kilder lokalt uten nye eksterne kall.

Scrapede priser kobles til en entydig referansekamp med samme hjemme-/bortelag og nøyaktig kampstart. Noen norske landslagsnavn har eksplisitte engelske aliaser. Ukjente eller tvetydige kamper hoppes over. RedDice må oppfylle de samme eksisterende filtrene som Coolbet: minst tre referansebookmakere, matching av marked/linje, edge fra 3 til 20 prosent og beregnet innsats over €0,10. RedDice brukes ikke som referanse for sin egen edge.

Automatisk RedDice-henting bruker Altenars JSON-endepunkt `GetEvents` direkte, uten nettleser eller innlogging. Den henter fotballoversikten på tvers av tilgjengelige ligaer og datoer (`sportId=66`, `timePeriod=0`), i stedet for kortlisten fra `GetTopEvents`. Live-test 29. september 2026 ga 2 964 gyldige 1X2-priser fra 988 kommende kamper i 140 ligaer/turneringer. Antall og dekning varierer med API-tilbudet. Bare verifiserte fulltid 1X2-markeder importeres automatisk; manuell DOM-import støtter fortsatt også halvmålslinjer. Ved API-feil eller uventet paginering beholdes tidligere priser med opprinnelig tidspunkt og synlig hentefeil.

Trinnvis veiledning med eksportskript, importkommando og feilsøking: [RedDice-oppsett](REDDICE_SETUP.md).


## Marathonbet via direkte API

### Full Kelly botpanel

Overvåkingen skanner Marathonbet-anbefalinger etter hver fullførte runde. Den bruker
kun fersk og automatisk verifisert kontosaldo i EUR eller NOK (fra lokal kontosynkronisering),
og regner `min(saldo × edge / (odds − 1), maksinnsats)` avrundet ned til cent/øre.
Standardtaket er 10 EUR eller 100 NOK i kontovalutaen; dette er separate tak,
ikke en løpende valutakonvertering. Planer under konfigurert minsteinnsats
(2,16 NOK for Marathonbet-kontoen eller 0,10 EUR) hoppes over; boten øker ikke
full Kelly-beløpet til bookmakerens minimum. Hver Marathonbet-kamp kan
planlegges én gang, også om vår interne kamp-ID endres: bookmakerens egen
kamp-ID er en ekstra duplikatsperre. Det går
minst 600 sekunder mellom planene. Endre `MARATHONBET_BOT_INTERVAL_SECONDS` i
`backend/.env` (sett `0` for ingen tidsgrense) og
`MARATHONBET_BOT_MAX_STAKE_EUR` eller `MARATHONBET_BOT_MAX_STAKE_NOK` for innsatsgrensen; start backend på nytt.

Botpanelet på forsiden viser siste skann, grunn til venting, neste mulige plan
og en varig aktivitetslogg. `GET /api/marathonbet-bot` gir de samme dataene
lokalt. `POST /api/marathonbet-bot/scan` kjører en lokal skann manuelt.
Start `sync-kontosaldo.command` for løpende saldokontroll. Den kjører allerede
`--watch` for alle konfigurerte kontoer, inkludert Marathonbet. Ikke start en
egen Marathonbet-synkronisering samtidig; begge vil bruke den samme lagrede
nettleserprofilen. Overvåkingen må også være startet i appen. Uten fersk saldo
venter boten.

**Live innsending er deaktivert som standard.** Den valgfrie Playwright-adapteren
bruker den lokalt lagrede Marathonbet-profilen og forsøker ett enkeltspill via
kampsiden når både `MARATHONBET_BOT_LIVE_ENABLED=true` og
`MARATHONBET_BOT_ONE_CLICK_DISABLED_CONFIRMED=true` er satt i `backend/.env`.
Den kontrollerer kamp, fulltid 1X2, utfall, odds og kupongens minsteinnsats.
Hvis kupongkontrollen feiler før innsending, blir nettleservinduet stående åpent
i 120 sekunder slik at du kan ta skjermbilde. Endre
`MARATHONBET_BOT_DIAGNOSTIC_HOLD_SECONDS` i `backend/.env` til 0–300 sekunder
om du ønsker en annen varighet. Stopp av overvåkingen avslutter pausen tidligere.
Tilgjengelig saldo leses fra Marathonbets kontoside i samme nettleserøkt både
før oddsvalg og rett før innsending. Et forsøk registreres før nettleseren åpnes;
samme kamp eller bookmakerens kamp-ID prøves aldri automatisk igjen, heller
ikke hvis bekreftelsen uteblir. `unknown` setter alle nye live-forsøk på pause.
Etter å ha kontrollert Marathonbets spillhistorikk kan kontoeieren markere
forsøket som funnet eller ikke funnet i botpanelet. Den samme kampen prøves
ikke igjen. Adapteren er testet med mock, men ingen ekte innsending
eller kvittering er verifisert. Kontoeieren må kontrollere at ettklikksbetting
er avslått i den lagrede nettleserprofilen før live-modus brukes: valg av odds
kan ellers sende et spill før boten får kontrollert innsatsen. Marathonbets
[regler for spill](https://www.marathonbet.com/en/help/betting-rules/placing-a-bet)
beskriver denne funksjonen og at uklare resultater må avklares i spillhistorikken.
Publiserte [vilkår](https://www.marathonbet.com/en/help/terms-and-conditions)
omtaler også automatisert betting som mulig grunnlag for kontotiltak.

«Fetch latest odds» henter også Marathonbet fra `new.marathonbet.com/eag/event-line/api/v1/sports/11/containers/prematch`, etterfulgt av `/tournaments/{treeId}` for hver liga. Dette er nettsidens offentlige JSON-kilde, uten innlogging, cookies eller tokens. Hentingen bruker systemets `curl` (må være installert); HTTP-klienten `httpx` fikk 403 i live-testen. Ingen nettleser er nødvendig.

Dekning: kommende fotballkamper på tvers av tilgjengelige ligaer, fulltid 1X2. Livekamper, øvrige idretter, handicap og over/under tas ikke inn. Prisene konverteres fra API-ets brøkformat til desimalodds. Live-test 29. september 2026 ga 3 117 priser fra 1 039 kamper i 116 ligaer. Ligaene hentes med opptil fire samtidige forespørsler og 120 sekunders samlet tidsgrense. Dette er et udokumentert nettsted-API som kan endres, ikke en garantert komplett feed.

Marathonbet bruker samme kampmatching, referansekrav, edge- og ferskhetsfiltre som Reddice. Umatchede priser lagres og vurderes igjen ved senere skanning. Ved feil beholdes tidligere priser med opprinnelig tidspunkt og synlig hentefeil. En vellykket henting erstatter det tidligere API-uttrekket. Den eksisterende innstillingen `MARATHONBET_FEED_MATCHES_ACCOUNT` gjelder kun Marathonbet-feeden fra The Odds API, ikke denne direkte integrasjonen.

Bare Marathonbet, uten Odds API-credits:

```sh
curl --fail-with-body -X POST http://127.0.0.1:8000/api/marathonbet/refresh
```

`GET /api/marathonbet/odds` viser lagrede priser, ferskhet og hentestatus. Det må gå minst ett minutt mellom hentinger. Start backend på nytt for å opprette de nye databasetabellene.

## BetInAsia BLACK via WebSocket

«Fetch latest odds» forsøker også BLACKs `cpricefeed`, med en sesjon som legges lokalt i `backend/.env`. Adapteren leser kommende fotballkamper fra hele den innledende strømmen, i grupper på 50, med fulltid 1X2 og bruker de samme analysefiltrene som de andre kildene. Manglende sesjon vises som hentefeil uten å hindre de andre kildene.

**Status: live-verifisert 28. september 2026 med autentisert lokal sesjon: 138 priser fra 46 kommende kamper.** Prisene er oversiktspriser, ikke kupongbekreftede priser eller innsatsgrenser. Se [lokalt BLACK-oppsett](BETINASIA_SETUP.md). Tokenet skal ikke deles i chat eller Git.

## Norsk Tipping via direkte API

«Fetch latest odds» henter også åpne fulltid HUB-priser fra Norsk Tippings offentlige dagskupong for de neste 14 dagene (inkludert i dag). Ingen token eller innlogging kreves. Live-test 29. september 2026 ga 306 priser fra 102 kommende fotballkamper i 16 ligaer. Priser matches mot samme referansefeed og vurderes med samme filtre som Reddice og Marathonbet. Start backend på nytt etter oppdateringen. Se [Norsk Tipping-oppsett](NORSK_TIPPING_SETUP.md) for dekning, API-kommando og feilhåndtering.


## Betway

Betway er integrert i **Fetch latest odds**, automatisk overvåking og felles
oddsanalyse. Hentingen leser strukturerte kampdata fra den offentlige
[All-oversikten](https://betway.com/g/en/sports/cat/soccer/all), uten innlogging eller API-nøkkel.
Adapteren går gjennom alle ligaene under All og henter kommende kamper med vanlig fulltid 1X2.
Komprimerte svar og åtte samtidige ligaforespørsler ga omtrent 14 sekunder i live-testen
29. september; faktisk tid varierer.
Start backend på nytt for å opprette tabellene. Se [BETWAY_SETUP.md](BETWAY_SETUP.md).

## Polymarket

Polymarket er inkludert i **Fetch latest odds**, automatisk overvåking og felles
oddsanalyse via Gamma (kampoversikt) og CLOB (aktuelle kjøpspriser), uten innlogging eller API-nøkkel.
Adapteren henter kommende fulltid 1X2-kamper og konverterer kjøpsprisene til
desimalodds med markedets takergebyr inkludert. Live-test 29. september 2026:
1 980 priser fra 660 kamper i 56 ligaer. Se [Polymarket-oppsett](POLYMARKET_SETUP.md)
for prisberegning, dekning, begrensninger og API-endepunkter.

## Pinnacle som referansekilde

**Fetch latest odds** henter også Pinnacles offentlige gjestefeed. Pinnacle
bidrar bare til edge-beregningen for andre bookmakere og kan aldri bli en
anbefalt spilldestinasjon. Fulltid 1X2, kampmatching og familiededuplisering
bruker de samme analysereglene som øvrige sammenligningsdata.
Gjestefeeden er mellomlagret i omtrent 15 minutter; kildealderen bevares og
prisene utløper etter 30 minutter. Se [Pinnacle-oppsett](PINNACLE_SETUP.md).

## Direktelenker fra recommendations

Anbefalingskortene åpner den aktuelle kampen hos Betway, Marathonbet,
Norsk Tipping, BetInAsia BLACK og Polymarket. Utfallet velges manuelt på kampsiden;
lenkene plasserer ikke spill. «Copy selection» inkluderer også lenken.

Rutene ble kontrollert mot offentlig nettstedskode 29. september 2026:
Betway `/g/en/sports/event/{eventId}`, Marathonbet
`/en/betting/event/{sportSlug}/{champSlug}/{matchSlug}` (slugs fra feeden),
Norsk Tipping `/sport/oddsen?event={idfoevent}` og BLACK
`/sportsbook#event-feed={eventId}` (nettsidens Share Event-format).
Betway, Norsk Tipping og BLACK fungerer også med allerede lagrede kamp-ID-er;
Marathonbet får lenken ved neste henting. Polymarket beholder lenken fra feeden.

Kun HTTPS-lenker på riktig bookmakerdomene godtas. RedDice og Coolbet bruker
fortsatt en tydelig merket generell lenke når ingen verifisert kamplenk er
levert. Importerte direkteuttrekk kan angi `event_url`; ugyldige lenker fjernes
uten at ellers gyldige odds går tapt.

## Betfair Exchange som referansekilde

**Fetch latest odds** starter også en vedvarende Betfair Exchange Stream API-
forbindelse. Betfair bidrar bare til edge-beregningen, som Pinnacle, og blir
aldri anbefalt bookmaker. Adapteren leser kommende fotballkamper med fulltid
1X2 og beste back-priser; den krever lokal Live App Key og sesjonstoken.
Se [Betfair-oppsett](BETFAIR_SETUP.md) for tilgang, dekningsgrenser og status.

### Lokal kontosaldo

Saldo for alle sidene i Recommendation kan registreres manuelt eller leses gjennom egne lokale,
innloggede nettleserprofiler. Første oppsett krever at du velger og bekrefter saldofelt og valuta per side.
Se [kontosaldo-guiden](ACCOUNT_BALANCES_SETUP.md) for installasjon, innlogging, synkronisering og frakobling.
Start `sync-kontosaldo.command` for løpende lesing av alle konfigurerte kontoer i ett Terminal-vindu.

### Åpne sidene manuelt i Playwright Chromium

Kjør disse fra prosjektmappen i Terminal. Hver kommando åpner ett eget Chromium-vindu
for manuell inspeksjon og testing. Lukk vinduet før du starter neste kommando.
Kjør `start-backend.command` først dersom Python-miljøet eller Chromium ikke er installert.

```sh
# Polymarket
backend/.venv/bin/python -m playwright open --browser chromium 'https://polymarket.com/sports/soccer/games'
# Betway
backend/.venv/bin/python -m playwright open --browser chromium 'https://betway.com/g/en/sports'
# Reddice
backend/.venv/bin/python -m playwright open --browser chromium 'https://reddice.com/'
# Marathonbet
backend/.venv/bin/python -m playwright open --browser chromium 'https://new.marathonbet.com/en/betting'
# BetInAsia BLACK
backend/.venv/bin/python -m playwright open --browser chromium 'https://black.betinasia.com/'
# Coolbet
backend/.venv/bin/python -m playwright open --browser chromium 'https://coolbet.com/'
# Norsk Tipping
backend/.venv/bin/python -m playwright open --browser chromium 'https://www.norsk-tipping.no/sport/oddsen'
# Pinnacle
backend/.venv/bin/python -m playwright open --browser chromium 'https://www.pinnacle.com/'
# Betfair Exchange
backend/.venv/bin/python -m playwright open --browser chromium 'https://www.betfair.com/exchange/'
```

Disse kommandoene bruker en midlertidig nettleserøkt. For å inspisere en allerede
lagret, innlogget Chromium-profil, stopp først `sync-kontosaldo.command` og
Marathonbet-overvåkingen. Åpne deretter for eksempel Marathonbet slik:

```sh
backend/.venv/bin/python -m playwright open --browser chromium \
  --user-data-dir backend/data/accounts/marathonbet/profile \
  'https://new.marathonbet.com/en/betting'
```

Bytt `marathonbet` og adressen med den aktuelle siden fra listen over.
Ikke åpne samme lagrede profil i to vinduer samtidig. Den automatiske
Reddice-synkroniseringen bruker WebKit, selv om Chromium-kommandoen over
kan brukes til manuell testing.
