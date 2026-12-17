import logging
from datetime import datetime, timezone
from typing import Any

import httpx

# Retained only for legacy parser tests. No environment or account access.
ODDS_API_KEY = None
ODDS_API_MARKETS = "h2h,totals"
ODDS_API_REGIONS = "uk,eu"
ODDS_API_SPORTS = "soccer_epl"
ODDS_API_TOTAL_LINE = 2.5

logger = logging.getLogger(__name__)

ODDS_API_BASE_URL = "https://api.the-odds-api.com/v4"

SPORT_LABELS = {
    "soccer_epl": "Premier League",
    "soccer_spain_la_liga": "La Liga",
    "soccer_italy_serie_a": "Serie A",
    "soccer_germany_bundesliga": "Bundesliga",
    "soccer_france_ligue_one": "Ligue 1",
    "soccer_netherlands_eredivisie": "Eredivisie",
    "soccer_portugal_primeira_liga": "Primeira Liga",
    "soccer_belgium_first_div": "Belgium First Division",
    "soccer_denmark_superliga": "Danish Superliga",
    "soccer_sweden_allsvenskan": "Allsvenskan",
    "soccer_norway_eliteserien": "Eliteserien",
    "soccer_turkey_super_league": "Turkish Super League",
    "soccer_uefa_champs_league": "Champions League",
    "soccer_uefa_europa_league": "Europa League",
    "soccer_uefa_europa_conference_league": "Conference League",
    "soccer_fifa_world_cup": "World Cup",
}


def _configured_sports() -> list[str]:
    sports = [
        sport.strip()
        for sport in ODDS_API_SPORTS.split(",")
        if sport.strip()
    ]

    if not sports:
        raise RuntimeError("Missing ODDS_API_SPORTS in backend/.env")

    return sports


async def fetch_football_odds() -> list[dict[str, Any]]:
    api_key = ODDS_API_KEY

    if not api_key:
        raise RuntimeError("Missing ODDS_API_KEY in backend/.env")

    sports = _configured_sports()
    regions = ODDS_API_REGIONS.replace(" ", "")
    markets = ODDS_API_MARKETS.replace(" ", "")

    params = {
        "apiKey": api_key,
        "regions": regions,
        "markets": markets,
        "oddsFormat": "decimal",
        "dateFormat": "iso",
        "includeLinks": "true",
        "includeSids": "true",
    }

    events: list[dict[str, Any]] = []
    skipped_sports: list[str] = []

    async with httpx.AsyncClient(timeout=20) as client:
        for sport in sports:
            url = f"{ODDS_API_BASE_URL}/sports/{sport}/odds"
            response = await client.get(url, params=params)

            if response.status_code == 404:
                skipped_sports.append(sport)
                continue

            if response.status_code != 200:
                try:
                    error = response.json()
                except ValueError:
                    error = {}
                if isinstance(error, dict) and error.get("error_code") == "OUT_OF_USAGE_CREDITS":
                    message = (
                        "The Odds API: Du er tom for API-credits. "
                        "Vent til kvoten fornyes, eller sjekk abonnementet ditt. "
                        "Du kan fortsatt bruke Scan saved odds uten API-credits."
                    )
                    # Log only our message, never a request URL containing the API key.
                    logger.warning(message)
                    raise RuntimeError(message)
                raise RuntimeError(
                    "Odds API error "
                    f"{response.status_code} for {sport}: "
                    f"{response.text}"
                )

            data = response.json()

            if not isinstance(data, list):
                raise RuntimeError(
                    f"Unexpected response format from Odds API for {sport}"
                )

            for event in data:
                if isinstance(event, dict):
                    event.setdefault("sport_key", sport)
                    event.setdefault(
                        "sport_title",
                        SPORT_LABELS.get(sport, sport),
                    )

            events.extend(data)

    if not events and skipped_sports:
        skipped = ", ".join(skipped_sports)
        raise RuntimeError(
            "No Odds API sports could be fetched. "
            f"Skipped unavailable sport keys: {skipped}"
        )

    return events


def _find_market(
    bookmaker: dict[str, Any],
    market_key: str,
) -> dict[str, Any] | None:
    return next(
        (
            market
            for market in bookmaker.get("markets", [])
            if market.get("key") == market_key
        ),
        None,
    )


def _extract_h2h_prices(
    market: dict[str, Any],
) -> dict[str, float]:
    prices: dict[str, float] = {}

    for outcome in market.get("outcomes", []):
        name = outcome.get("name")
        price = outcome.get("price")

        if not name or price is None:
            continue

        try:
            decimal_price = float(price)
        except (TypeError, ValueError):
            continue

        if decimal_price > 1:
            prices[str(name)] = decimal_price

    return prices


def _extract_total_prices(
    market: dict[str, Any] | None,
    wanted_line: float,
) -> tuple[float | None, float | None]:
    if not market:
        return None, None

    over_odds: float | None = None
    under_odds: float | None = None

    for outcome in market.get("outcomes", []):
        outcome_name = str(outcome.get("name", "")).strip().lower()

        try:
            point = float(outcome.get("point"))
            price = float(outcome.get("price"))
        except (TypeError, ValueError):
            continue

        if abs(point - wanted_line) > 0.001:
            continue

        if price <= 1:
            continue

        if outcome_name == "over":
            over_odds = price
        elif outcome_name == "under":
            under_odds = price

    return over_odds, under_odds


def _quote_updated_at(bookmaker, markets):
    timestamps = []
    for market in markets:
        if market is None:
            continue
        value = market.get("last_update") or bookmaker.get("last_update")
        try:
            timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                return None
            timestamps.append(timestamp.astimezone(timezone.utc))
        except (TypeError, ValueError):
            return None
    return min(timestamps).isoformat() if timestamps else None


def convert_odds_api_to_rows(
    events: list[dict[str, Any]],
) -> list[tuple]:
    rows: list[tuple] = []

    for event in events:
        fixture_id = str(event["id"])
        league = str(
            event.get("sport_title")
            or SPORT_LABELS.get(str(event.get("sport_key")), "")
            or event.get("sport_key")
            or "Unknown league"
        )
        kickoff = str(event["commence_time"])
        home_team = str(event["home_team"])
        away_team = str(event["away_team"])

        for bookmaker in event.get("bookmakers", []):
            bookmaker_name = (
                bookmaker.get("title")
                or bookmaker.get("key")
                or "Unknown bookmaker"
            )

            h2h_market = _find_market(bookmaker, "h2h")

            # Appen trenger fremdeles 1X2-oddsen for å lage hovedanalysen.
            if not h2h_market:
                continue

            prices = _extract_h2h_prices(h2h_market)

            home_odds = prices.get(home_team)
            away_odds = prices.get(away_team)
            draw_odds = prices.get("Draw")

            if not home_odds or not away_odds or not draw_odds:
                continue

            totals_market = _find_market(bookmaker, "totals")

            over_odds, under_odds = _extract_total_prices(
                totals_market,
                ODDS_API_TOTAL_LINE,
            )

            rows.append(
                (
                    fixture_id,
                    league,
                    kickoff,
                    home_team,
                    away_team,
                    str(bookmaker_name),
                    home_odds,
                    draw_odds,
                    away_odds,
                    ODDS_API_TOTAL_LINE
                    if over_odds and under_odds
                    else None,
                    over_odds,
                    under_odds,
                    _quote_updated_at(bookmaker, [
                        h2h_market, totals_market if over_odds and under_odds else None,
                    ]),
                )
            )

    return rows
