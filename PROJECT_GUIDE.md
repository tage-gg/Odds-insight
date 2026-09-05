# Project Guide

## Current method

For each bookmaker and match:

1. Convert decimal odds to raw implied probabilities: `1 / odds`.
2. Add the three probabilities to obtain the overround.
3. Divide each probability by the overround to remove the margin proportionally.
4. Average the normalized home, draw and away probabilities across bookmakers.
5. Convert consensus probability to fair odds: `1 / probability`.
6. Compare consensus with the best offered price:

```text
estimated edge = consensus probability × best decimal odds - 1
```

The agreement score measures how closely the bookmakers' normalized probabilities match. More bookmakers provide a small confidence bonus, but this is not a statistical guarantee.

## Limitations

This first version is a market-consensus tool, not a complete football model. Bookmakers are not independent and often react to the same market makers. It does not yet account for injuries, lineups, xG, rest, weather, team ratings, liquidity, stale prices or opening/closing movement.

## Recommended next stages

### 1. Odds provider adapter

Add legal data-provider integrations under `backend/app/providers/`. Normalize provider data into the existing fixture/odds format. Do not scrape bookmakers without checking their terms and applicable law.

Suggested interface:

```python
class OddsProvider:
    async def get_upcoming_matches(self, competition: str):
        ...
```

### 2. Odds history

Store snapshots with `captured_at`, then measure line movement, stale prices, closing-line value and which sources move first.

### 3. Weight bookmakers

Replace the plain average with a weighted average based on historical calibration, lower overround, freshness, liquidity and closing-price accuracy.

### 4. Independent football model

Start with a Poisson goals model using attack strength, defence strength and home advantage. Later add Elo, xG and player availability. Compare market probability, model probability and a blended probability.

### 5. Backtesting

Save every prediction before kickoff, including timestamp, price, probability and edge. Track ROI, yield, Brier score, log loss, calibration, closing-line value and maximum drawdown. Never rewrite old predictions after results are known.

### 6. Paper betting

Build a virtual bankroll and simulated bet ledger before any real automation. Include rejected bets and odds that moved before execution.

### 7. Automation

The current project deliberately has no betting endpoint. Automated wagering should only be considered where the bookmaker officially permits API automation and applicable terms/law permit it. Add stake caps, daily loss limits, an emergency stop and secure credential storage.

## Repo-to-text

The included `repo-to-text.config.json` excludes dependencies, secrets, virtual environments, databases and generated builds. A typical command may look like:

```bash
repo-to-text . --output repo.txt
```

Run your installed tool with `--help` because command names/config formats vary.

## Troubleshooting

### `uvicorn: command not found`

Activate the virtual environment and run:

```bash
python -m uvicorn app.main:app --reload --port 8000
```

### npm says the current directory was removed

Open a fresh Terminal and `cd` into the extracted project's real `frontend` directory before running `npm install`.

### Frontend cannot connect

Confirm backend is running on port 8000 and that `frontend/.env` contains:

```text
VITE_API_URL=http://localhost:8000
```

## Git

```bash
git init
git add .
git commit -m "Initial local odds analyser"
```
