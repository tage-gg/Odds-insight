import csv
import io
from contextlib import nullcontext

from .target_quotes import provider_quotes, store_quotes

from .analysis import analyse_fixture
from .database import database
from .demo_data import DEMO_ROWS
from .providers.the_odds_api import (
    convert_odds_api_to_rows,
    fetch_football_odds,
)


def _optional_float(value):
    if value is None:
        return None

    text = str(value).strip()

    if not text:
        return None

    return float(text)


def _insert_rows(rows, source="csv", connection=None):
    fixture_ids = set()
    count = 0

    with (database() if connection is None else nullcontext(connection)) as connection:
        for row in rows:
            quote_updated_at = row[12] if len(row) == 13 else None
            row = row[:12]
            if len(row) == 11:
                (
                    fixture_id,
                    kickoff,
                    home_team,
                    away_team,
                    bookmaker,
                    home_odds,
                    draw_odds,
                    away_odds,
                    total_line,
                    over_odds,
                    under_odds,
                ) = row
                league = "Premier League"
            else:
                (
                    fixture_id,
                    league,
                    kickoff,
                    home_team,
                    away_team,
                    bookmaker,
                    home_odds,
                    draw_odds,
                    away_odds,
                    total_line,
                    over_odds,
                    under_odds,
                ) = row

            connection.execute(
                """
                INSERT OR REPLACE INTO fixtures(
                    fixture_id,
                    league,
                    kickoff,
                    home_team,
                    away_team
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    fixture_id,
                    league,
                    kickoff,
                    home_team,
                    away_team,
                ),
            )

            connection.execute(
                """
                INSERT OR REPLACE INTO odds(
                    fixture_id,
                    bookmaker,
                    home_odds,
                    draw_odds,
                    away_odds,
                    total_line,
                    over_odds,
                    under_odds,
                    source,
                    quote_updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fixture_id,
                    bookmaker,
                    home_odds,
                    draw_odds,
                    away_odds,
                    total_line,
                    over_odds,
                    under_odds,
                    source,
                    quote_updated_at,
                ),
            )

            fixture_ids.add(fixture_id)
            count += 1

    return len(fixture_ids), count


def replace_with_demo_data():
    with database() as connection:
        connection.execute("DELETE FROM odds")
        connection.execute("DELETE FROM fixtures")
        connection.execute("DELETE FROM target_quotes")

    return _insert_rows(DEMO_ROWS, source="demo")


def ensure_demo_data():
    with database() as connection:
        count = connection.execute(
            "SELECT COUNT(*) AS total FROM fixtures"
        ).fetchone()["total"]

    if count == 0:
        replace_with_demo_data()


async def refresh_real_odds():
    events = await fetch_football_odds()
    rows = convert_odds_api_to_rows(events)

    if not rows:
        raise ValueError(
            "No usable 1X2 odds found from provider"
        )

    with database() as connection:
        connection.execute("DELETE FROM odds")
        connection.execute("DELETE FROM fixtures")

        result = _insert_rows(rows, source="live", connection=connection)
        connection.execute("DELETE FROM target_quotes WHERE source = 'the-odds-api'")
        # Remove expired fixture mappings from external adapters as well.
        connection.execute("DELETE FROM target_quotes WHERE fixture_id NOT IN (SELECT fixture_id FROM fixtures)")
        fixture_ids = {row[0] for row in rows}
        quotes = [quote for quote in provider_quotes(events) if quote.fixture_id in fixture_ids]
        store_quotes(quotes, connection=connection, source='the-odds-api')
        return result


def get_all_analyses():
    with database() as connection:
        fixtures = connection.execute(
            "SELECT * FROM fixtures ORDER BY kickoff"
        ).fetchall()

        result = []

        for fixture in fixtures:
            rows = connection.execute(
                """
                SELECT *
                FROM odds
                WHERE fixture_id = ?
                ORDER BY bookmaker
                """,
                (fixture["fixture_id"],),
            ).fetchall()

            if rows:
                result.append(
                    analyse_fixture(
                        dict(fixture),
                        [dict(row) for row in rows],
                    )
                )

        return result


def get_analysis(fixture_id):
    with database() as connection:
        fixture = connection.execute(
            """
            SELECT *
            FROM fixtures
            WHERE fixture_id = ?
            """,
            (fixture_id,),
        ).fetchone()

        if not fixture:
            return None

        rows = connection.execute(
            """
            SELECT *
            FROM odds
            WHERE fixture_id = ?
            ORDER BY bookmaker
            """,
            (fixture_id,),
        ).fetchall()

        return analyse_fixture(
            dict(fixture),
            [dict(row) for row in rows],
        )


def import_csv_bytes(content):
    reader = csv.DictReader(
        io.StringIO(content.decode("utf-8-sig"))
    )

    required = {
        "fixture_id",
        "kickoff",
        "home_team",
        "away_team",
        "bookmaker",
        "home_odds",
        "draw_odds",
        "away_odds",
    }

    if (
        not reader.fieldnames
        or not required.issubset(reader.fieldnames)
    ):
        raise ValueError("CSV is missing required columns")

    rows = []

    for row in reader:
        fixture_id = row["fixture_id"].strip()

        home_odds = float(row["home_odds"])
        draw_odds = float(row["draw_odds"])
        away_odds = float(row["away_odds"])

        if (
            not fixture_id
            or min(home_odds, draw_odds, away_odds) <= 1
        ):
            raise ValueError(
                "Invalid fixture_id or decimal odds"
            )

        total_line = _optional_float(row.get("total_line"))
        over_odds = _optional_float(row.get("over_odds"))
        under_odds = _optional_float(row.get("under_odds"))

        supplied_total_values = [
            total_line,
            over_odds,
            under_odds,
        ]

        has_some_total_values = any(
            value is not None
            for value in supplied_total_values
        )

        has_all_total_values = all(
            value is not None
            for value in supplied_total_values
        )

        if has_some_total_values and not has_all_total_values:
            raise ValueError(
                "total_line, over_odds and under_odds "
                "must either all be supplied or all be empty"
            )

        if (
            has_all_total_values
            and (
                over_odds is None
                or under_odds is None
                or over_odds <= 1
                or under_odds <= 1
            )
        ):
            raise ValueError("Invalid over/under decimal odds")

        rows.append(
            (
                fixture_id,
                row.get("league", "").strip()
                or "Premier League",
                row["kickoff"].strip(),
                row["home_team"].strip(),
                row["away_team"].strip(),
                row["bookmaker"].strip(),
                home_odds,
                draw_odds,
                away_odds,
                total_line,
                over_odds,
                under_odds,
            )
        )

    if not rows:
        raise ValueError("CSV contains no odds rows")

    return _insert_rows(rows)
