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
€10 reference bankroll, full Kelly rounded down to cents. Calculations below the €0.10
minimum show no stake; the previous 2% cap is removed. The reference bankroll is not an account balance. Numeric odds and
probability calculations remain in the backend.

**Fetch latest odds** explicitly calls The Odds API and uses credits. **Scan saved
odds** recalculates selections using the local database with no provider calls.
The page also reloads stored results every minute without spending provider credits.
Expired data stays expired during local scans; it never triggers an automatic fetch. See the setup guide for supported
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
