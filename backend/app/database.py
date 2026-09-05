import sqlite3
from contextlib import contextmanager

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

    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.executescript(
            """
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

            CREATE TABLE IF NOT EXISTS paper_bankroll (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                starting_bankroll REAL NOT NULL,
                current_bankroll REAL NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS paper_bets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fixture_id TEXT NOT NULL,
                league TEXT NOT NULL,
                kickoff TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                market TEXT NOT NULL,
                selection TEXT NOT NULL,
                selection_label TEXT NOT NULL,
                line REAL,
                bookmaker TEXT NOT NULL,
                odds REAL NOT NULL,
                edge REAL NOT NULL,
                consensus_probability REAL NOT NULL,
                fair_odds REAL NOT NULL,
                stake REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                pnl REAL NOT NULL DEFAULT 0,
                placed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                settled_at TEXT,
                UNIQUE(fixture_id, market, selection, line)
            );

            CREATE TABLE IF NOT EXISTS match_results (
                fixture_id TEXT PRIMARY KEY,
                home_score INTEGER NOT NULL,
                away_score INTEGER NOT NULL,
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(fixture_id) REFERENCES fixtures(fixture_id)
            );
            """
        )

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
