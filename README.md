# Premier League Odds Analyser

Private, local-only football odds analysis app using a Python/FastAPI backend and React/Vite/TypeScript frontend.

It imports 1X2 decimal odds from several bookmakers, removes each bookmaker's margin, averages the resulting probabilities, calculates fair odds, finds the best available price and estimates the edge against the market consensus.

## Included now

- Local SQLite database
- Demo Premier League-style fixtures
- CSV import
- De-vigged bookmaker probabilities
- Consensus probabilities and fair odds
- Best odds and estimated edge
- Bookmaker agreement score
- Paper betting bot with saved bankroll and bet ledger
- Responsive localhost dashboard
- Repo-to-text configuration
- Detailed development guide
- No bet placement and no public deployment

## Requirements

- Python 3.11+
- Node.js 20+
- npm

## Start backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Use `python -m uvicorn` rather than only `uvicorn`; this avoids the common `command not found` issue.

API: http://localhost:8000  
Docs: http://localhost:8000/docs

## Real odds competitions

The Odds API integration reads comma-separated sport keys from
`backend/.env`:

```env
ODDS_API_SPORTS=soccer_epl,soccer_spain_la_liga,soccer_italy_serie_a,soccer_germany_bundesliga,soccer_france_ligue_one,soccer_netherlands_eredivisie,soccer_portugal_primeira_liga,soccer_belgium_first_div,soccer_denmark_superliga,soccer_sweden_allsvenskan,soccer_norway_eliteserien,soccer_turkey_super_league,soccer_uefa_champs_league,soccer_uefa_europa_league,soccer_uefa_europa_conference_league,soccer_fifa_world_cup
```

The default set includes Premier League, La Liga, Serie A, Bundesliga,
Ligue 1, Eredivisie, Primeira Liga, Belgium First Division, Danish
Superliga, Allsvenskan, Eliteserien, Turkish Super League, Champions
League, Europa League, Conference League and World Cup. Add or remove
sport keys there to control which competitions are fetched when you click
"Fetch real odds".

## Start frontend

Open another Terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173

## Paper betting bot

The dashboard includes a Paper Bot panel. Choose a starting bankroll,
minimum edge, max stake percentage, max bets and whether it should use
1X2, over/under, or both. Click `Run bot` to add new paper bets for
currently loaded selections above the chosen edge. Click `Reset and run`
to clear old paper bets, reset bankroll and immediately run the bot again.

Stake size uses 25% Kelly based on the app's consensus probability and
offered odds. The max stake percentage is a cap, so the bot can stake
less than that on weaker edges but never more than the cap.

When a match finishes, enter the home and away score in the Paper Bot
panel and click `Save score`. The app stores the result, settles every
open paper bet for that fixture and updates bankroll/P&L. Match bets are
settled from the final 1X2 result. Over/under bets are settled from total
goals; an exact total-line hit is treated as void and returns the stake.

Paper data is saved locally in `backend/data/odds.db` in the
`paper_bankroll`, `paper_bets` and `match_results` tables. The app does
not place real bets.

You can also double-click `start-backend.command` and `start-frontend.command` on macOS after extracting the ZIP.

## CSV format

```csv
fixture_id,league,kickoff,home_team,away_team,bookmaker,home_odds,draw_odds,away_odds
ars-che-1,Premier League,2026-08-15T16:30:00Z,Arsenal,Chelsea,Bookmaker A,1.90,3.80,4.20
```

One row is one bookmaker's odds for one fixture. The `league` column is optional for old files and defaults to Premier League. A sample is included under `sample-data/`.

## Privacy

The normal development setup binds to localhost. Data is stored in `backend/data/odds.db`. Do not deploy it or expose ports 5173/8000 if you want it to remain private.

## Important

This estimates probabilities from market prices; it does not know the true outcome. Positive estimated edge is not a guarantee of profit.
