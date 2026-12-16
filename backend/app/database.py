import sqlite3
from contextlib import closing, contextmanager

from .config import DATA_DIR, DATABASE_PATH


def _add_column_if_missing(
    connection: sqlite3.Connection,
    table_name: str,
    column_name: str,
    definition: str,
) -> None:
    columns = connection.execute(
        f"PRAGMA table_info({table_name})"
    ).fetchall()

    existing_columns = {column[1] for column in columns}

    if column_name not in existing_columns:
        connection.execute(
            f"ALTER TABLE {table_name} "
            f"ADD COLUMN {column_name} {definition}"
        )


def initialize_database():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(DATABASE_PATH)) as connection, connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS account_balances (
                account_id TEXT PRIMARY KEY,
                amount TEXT,
                currency TEXT,
                source TEXT,
                observed_at TEXT,
                error TEXT
            );

            CREATE TABLE IF NOT EXISTS fixtures (
                fixture_id TEXT PRIMARY KEY,
                league TEXT NOT NULL DEFAULT 'Premier League',
                kickoff TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS odds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fixture_id TEXT NOT NULL,
                bookmaker TEXT NOT NULL,
                home_odds REAL NOT NULL,
                draw_odds REAL NOT NULL,
                away_odds REAL NOT NULL,
                total_line REAL,
                over_odds REAL,
                under_odds REAL,
                captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(fixture_id, bookmaker),
                FOREIGN KEY(fixture_id) REFERENCES fixtures(fixture_id)
            );

            CREATE TABLE IF NOT EXISTS target_quotes (
                id TEXT PRIMARY KEY,
                fixture_id TEXT NOT NULL,
                bookmaker_id TEXT NOT NULL,
                source TEXT NOT NULL,
                payload TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reddice_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reddice_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS marathonbet_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS marathonbet_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS betway_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS betway_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS polymarket_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS polymarket_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS betfair_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS betfair_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pinnacle_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pinnacle_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS norsk_tipping_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS norsk_tipping_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS betinasia_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS betinasia_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS coolbet_quotes (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS coolbet_sync (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_attempt TEXT,
                last_success TEXT,
                error TEXT,
                skipped INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS manual_recommendations (
                id TEXT PRIMARY KEY,
                quote_snapshot TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS marathonbet_bot_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                recommendation_id TEXT NOT NULL,
                fixture_id TEXT NOT NULL,
                event_id TEXT,
                selection TEXT NOT NULL,
                decimal_odds REAL NOT NULL,
                edge REAL NOT NULL,
                bankroll_amount TEXT NOT NULL,
                stake_amount TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'EUR',
                status TEXT NOT NULL,
                detail TEXT NOT NULL,
                UNIQUE(fixture_id)
            );
            CREATE TABLE IF NOT EXISTS marathonbet_bot_state (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                last_scan_at TEXT NOT NULL,
                last_result TEXT NOT NULL
            );

            -- Remove storage for the retired simulation feature.
            DROP TABLE IF EXISTS paper_bets;
            DROP TABLE IF EXISTS paper_bankroll;
            DROP TABLE IF EXISTS match_results;
            """
        )

        _add_column_if_missing(
            connection, "odds", "source", "TEXT NOT NULL DEFAULT 'unknown'"
        )

        bot_columns = {row[1] for row in connection.execute('PRAGMA table_info(marathonbet_bot_events)')}
        if 'bankroll_eur' in bot_columns:
            connection.execute('ALTER TABLE marathonbet_bot_events RENAME COLUMN bankroll_eur TO bankroll_amount')
            connection.execute('ALTER TABLE marathonbet_bot_events RENAME COLUMN stake_eur TO stake_amount')
        _add_column_if_missing(connection, 'marathonbet_bot_events', 'currency', "TEXT NOT NULL DEFAULT 'EUR'")
        _add_column_if_missing(connection, 'marathonbet_bot_events', 'event_id', 'TEXT')
        connection.execute('''CREATE UNIQUE INDEX IF NOT EXISTS marathonbet_bot_event_id
            ON marathonbet_bot_events(event_id) WHERE event_id IS NOT NULL''')

        _add_column_if_missing(connection, "odds", "quote_updated_at", "TEXT")

        _add_column_if_missing(connection, "account_balances", "checks_passed", "INTEGER NOT NULL DEFAULT 0")

        # Oppgraderer en eksisterende database som ble laget
        # før over/under-feltene ble lagt til.
        _add_column_if_missing(
            connection,
            "fixtures",
            "league",
            "TEXT NOT NULL DEFAULT 'Premier League'",
        )
        _add_column_if_missing(
            connection,
            "odds",
            "total_line",
            "REAL",
        )
        _add_column_if_missing(
            connection,
            "odds",
            "over_odds",
            "REAL",
        )
        _add_column_if_missing(
            connection,
            "odds",
            "under_odds",
            "REAL",
        )


@contextmanager
def database():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    try:
        yield connection
        connection.commit()
    finally:
        connection.close()
