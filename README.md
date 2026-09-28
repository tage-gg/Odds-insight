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

Read [BETTING_SETUP.mp](BETTING_SETUP.mp) for the complete setup guide and the
remaining access requirements for Reddice, Marathonbet.com, BetInAsia BLACK,
Coolbet and Norsk Tipping.

The Odds API provides the reference market. A separate current quote from one
of your five destinations is required for a suggestion. Coolbet quotes are
imported from the provider when available. Marathon's regional mapping is opt-in;
the other destinations need an approved feed adapter. The app includes a validated,
authenticated target-quote import contract and a command-line import helper.

The frontend displays a shortlist and connection statuses. **Open bookmaker**
opens the supplied bookmaker link directly in a new tab, or an explicitly labelled
homepage fallback. No checkbox or intermediate review panel is required. Final wager
confirmation happens on the bookmaker website. No account login, stake submission
or accepted-bet tracking is connected.

The backend excludes your five target brands from reference calculations, requires
three reference bookmaker families, and compares their de-vigged probabilities with
the actual target price. Target quotes expire after five minutes; reference data
after thirty minutes. The frontend shows estimated edge and a suggested euro stake. Stake sizing uses a
€10 reference bankroll, full Kelly rounded down to cents. All qualifying selections per match are shown,
with no overall limit and only rounded stakes strictly above €0.10; the previous 2% cap is removed. The reference bankroll is not an account balance. Numeric odds and
probability calculations remain in the backend.

**Fetch latest odds** explicitly calls The Odds API and uses credits. **Scan saved
odds** recalculates selections using the local database with no provider calls.
The page also reloads stored results every minute without spending provider credits.
Scan saved odds includes expired prices for testing, clearly labels them and disables
their bookmaker link. It preserves original timestamps and never fetches automatically.
Already-started matches remain excluded. Normal loading shows only current selections. See the setup guide for supported
markets, screening thresholds, token setup, source adapters and limitations.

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

Automatisk RedDice-henting bruker nå Altenars JSON-endepunkt `GetTopEvents` direkte, uten nettleser eller innlogging. Live-test 26. september 2026 returnerte seks 1X2-priser fra to kommende fotballkamper. Dekningen er begrenset til API-ets toppkamper og verifiserte 1X2-markeder; hele nettstedet og automatiske over/under-priser er ikke dekket. Manuell DOM-import støtter fortsatt 1X2 og halvmålslinjer. Ved API-feil beholdes tidligere priser med opprinnelig tidspunkt og synlig hentefeil.

Trinnvis veiledning med eksportskript, importkommando og feilsøking: [RedDice-oppsett](REDDICE_SETUP.md).


## Marathonbet via direkte API

«Fetch latest odds» henter også Marathonbet fra `new.marathonbet.com/eag/event-line/api/v1/sports/top-events/prematch`. Dette er nettsidens offentlige JSON-kilde, uten innlogging, cookies eller tokens. Hentingen bruker systemets `curl` (må være installert); HTTP-klienten `httpx` fikk 403 i live-testen. Ingen nettleser er nødvendig.

Dekning: kommende toppkamper i fotball, fulltid 1X2. Livekamper, øvrige idretter, handicap og over/under tas ikke inn. Prisene konverteres fra API-ets brøkformat til desimalodds. Live-test 26. september 2026 ga 72 priser fra 24 kamper; to kamper ble utelatt av valideringen. Dette er et udokumentert nettsted-API som kan endres, ikke en garantert komplett feed.

Marathonbet bruker samme kampmatching, referansekrav, edge- og ferskhetsfiltre som Reddice. Umatchede priser lagres og vurderes igjen ved senere skanning. Ved feil beholdes tidligere priser med opprinnelig tidspunkt og synlig hentefeil. En vellykket henting erstatter det tidligere API-uttrekket. Den eksisterende innstillingen `MARATHONBET_FEED_MATCHES_ACCOUNT` gjelder kun Marathonbet-feeden fra The Odds API, ikke denne direkte integrasjonen.

Bare Marathonbet, uten Odds API-credits:

```sh
curl --fail-with-body -X POST http://127.0.0.1:8000/api/marathonbet/refresh
```

`GET /api/marathonbet/odds` viser lagrede priser, ferskhet og hentestatus. Det må gå minst ett minutt mellom hentinger. Start backend på nytt for å opprette de nye databasetabellene.

## BetInAsia BLACK via WebSocket

«Fetch latest odds» forsøker også BLACKs `cpricefeed`, med en sesjon som legges lokalt i `backend/.env`. Adapteren leser opptil 50 kommende fotballkamper med fulltid 1X2 og bruker de samme analysefiltrene som de andre kildene. Manglende sesjon vises som hentefeil uten å hindre de andre kildene.

**Status: live-verifisert 28. september 2026 med autentisert lokal sesjon: 138 priser fra 46 kommende kamper.** Prisene er oversiktspriser, ikke kupongbekreftede priser eller innsatsgrenser. Se [lokalt BLACK-oppsett](BETINASIA_SETUP.md). Tokenet skal ikke deles i chat eller Git.

## Norsk Tipping via direkte API

«Fetch latest odds» henter også åpne fulltid HUB-priser fra Norsk Tippings offentlige dagskupong for i dag og i morgen. Ingen token eller innlogging kreves. Live-test 28. september 2026 ga 78 priser fra 26 kommende fotballkamper. Priser matches mot samme referansefeed og vurderes med samme filtre som Reddice og Marathonbet. Start backend på nytt etter oppdateringen. Se [Norsk Tipping-oppsett](NORSK_TIPPING_SETUP.md) for dekning, API-kommando og feilhåndtering.
