import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

# BLACK reads its own setting on each poll. Do not pin a deleted .env value
# in the process environment or pass it on to subprocesses.
_black_from_shell = 'BETINASIA_SESSION_TOKEN' in os.environ
load_dotenv(ENV_PATH)
if not _black_from_shell:
    os.environ.pop('BETINASIA_SESSION_TOKEN', None)

DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = DATA_DIR / "odds.db"

# Provider lists Marathon Bet with a UK domain. Enable only after confirming
# that its prices and markets match this user's marathonbet.com account.
MARATHONBET_FEED_MATCHES_ACCOUNT = os.getenv("MARATHONBET_FEED_MATCHES_ACCOUNT", "false").lower() == "true"
