import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

load_dotenv(ENV_PATH)

DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = DATA_DIR / "odds.db"

DEFAULT_ODDS_API_SPORTS = ",".join(
    [
        "soccer_epl",
        "soccer_spain_la_liga",
        "soccer_italy_serie_a",
        "soccer_germany_bundesliga",
        "soccer_france_ligue_one",
        "soccer_netherlands_eredivisie",
        "soccer_portugal_primeira_liga",
        "soccer_belgium_first_div",
        "soccer_denmark_superliga",
        "soccer_sweden_allsvenskan",
        "soccer_norway_eliteserien",
        "soccer_turkey_super_league",
        "soccer_uefa_champs_league",
        "soccer_uefa_europa_league",
        "soccer_uefa_europa_conference_league",
        "soccer_fifa_world_cup",
    ]
)

ODDS_API_KEY = os.getenv("ODDS_API_KEY")
ODDS_API_SPORTS = os.getenv(
    "ODDS_API_SPORTS",
    os.getenv("ODDS_API_SPORT", DEFAULT_ODDS_API_SPORTS),
)
ODDS_API_REGIONS = os.getenv("ODDS_API_REGIONS", "uk,eu")
ODDS_API_MARKETS = os.getenv("ODDS_API_MARKETS", "h2h,totals")
ODDS_API_TOTAL_LINE = float(os.getenv("ODDS_API_TOTAL_LINE", "2.5"))

# Provider lists Marathon Bet with a UK domain. Enable only after confirming
# that its prices and markets match this user's marathonbet.com account.
MARATHONBET_FEED_MATCHES_ACCOUNT = os.getenv("MARATHONBET_FEED_MATCHES_ACCOUNT", "false").lower() == "true"
