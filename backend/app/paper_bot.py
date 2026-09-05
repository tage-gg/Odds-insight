from .database import database
from .service import get_all_analyses


def _row_to_bet(row):
    return {
        "id": row["id"],
        "fixture_id": row["fixture_id"],
        "league": row["league"],
        "kickoff": row["kickoff"],
        "home_team": row["home_team"],
        "away_team": row["away_team"],
        "market": row["market"],
        "selection": row["selection"],
        "selection_label": row["selection_label"],
        "line": row["line"],
        "bookmaker": row["bookmaker"],
        "odds": row["odds"],
        "edge": row["edge"],
        "consensus_probability": row["consensus_probability"],
        "fair_odds": row["fair_odds"],
        "stake": row["stake"],
        "status": row["status"],
        "pnl": row["pnl"],
        "placed_at": row["placed_at"],
        "settled_at": row["settled_at"],
        "home_score": row["home_score"],
        "away_score": row["away_score"],
        "result_recorded_at": row["result_recorded_at"],
    }


def _empty_bankroll():
    return {
        "starting_bankroll": 0.0,
        "current_bankroll": 0.0,
        "open_stakes": 0.0,
        "available_bankroll": 0.0,
        "settled_pnl": 0.0,
    }


def _get_bankroll(connection):
    row = connection.execute(
        """
        SELECT starting_bankroll, current_bankroll
        FROM paper_bankroll
        WHERE id = 1
        """
    ).fetchone()

    if not row:
        return _empty_bankroll()

    open_stakes = connection.execute(
        """
        SELECT COALESCE(SUM(stake), 0) AS total
        FROM paper_bets
        WHERE status = 'open'
        """
    ).fetchone()["total"]

    settled_pnl = connection.execute(
        """
        SELECT COALESCE(SUM(pnl), 0) AS total
        FROM paper_bets
        WHERE status != 'open'
        """
    ).fetchone()["total"]

    return {
        "starting_bankroll": row["starting_bankroll"],
        "current_bankroll": row["current_bankroll"],
        "open_stakes": open_stakes,
        "available_bankroll": row["current_bankroll"],
        "settled_pnl": settled_pnl,
    }


def _candidate_key(candidate):
    return (
        candidate["fixture_id"],
        candidate["market"],
        candidate["selection"],
        candidate["line"],
    )


def _selection_label(fixture, selection):
    if selection == "home":
        return fixture.home_team

    if selection == "away":
        return fixture.away_team

    if selection == "draw":
        return "Draw"

    return selection.title()


def _total_label(outcome):
    direction = "Over" if outcome.outcome == "over" else "Under"
    return f"{direction} {outcome.line:g}"


def _build_candidates(minimum_edge, include_match, include_totals):
    candidates = []

    for fixture in get_all_analyses():
        if include_match:
            for outcome in fixture.outcomes:
                if outcome.edge < minimum_edge:
                    continue

                candidates.append(
                    {
                        "fixture_id": fixture.fixture_id,
                        "league": fixture.league,
                        "kickoff": fixture.kickoff,
                        "home_team": fixture.home_team,
                        "away_team": fixture.away_team,
                        "market": "match",
                        "selection": outcome.outcome,
                        "selection_label": _selection_label(
                            fixture,
                            outcome.outcome,
                        ),
                        "line": None,
                        "bookmaker": outcome.best_bookmaker,
                        "odds": outcome.best_odds,
                        "edge": outcome.edge,
                        "consensus_probability": (
                            outcome.consensus_probability
                        ),
                        "fair_odds": outcome.fair_odds,
                    }
                )

        if include_totals:
            for outcome in fixture.totals:
                if outcome.edge < minimum_edge:
                    continue

                candidates.append(
                    {
                        "fixture_id": fixture.fixture_id,
                        "league": fixture.league,
                        "kickoff": fixture.kickoff,
                        "home_team": fixture.home_team,
                        "away_team": fixture.away_team,
                        "market": "total",
                        "selection": outcome.outcome,
                        "selection_label": _total_label(outcome),
                        "line": outcome.line,
                        "bookmaker": outcome.best_bookmaker,
                        "odds": outcome.best_odds,
                        "edge": outcome.edge,
                        "consensus_probability": (
                            outcome.consensus_probability
                        ),
                        "fair_odds": outcome.fair_odds,
                    }
                )

    return sorted(
        candidates,
        key=lambda candidate: (
            candidate["kickoff"],
            -candidate["edge"],
        ),
    )


def _quarter_kelly_fraction(candidate, max_fraction):
    odds = candidate["odds"]
    probability = candidate["consensus_probability"]
    decimal_profit = odds - 1

    if decimal_profit <= 0:
        return 0

    full_kelly = (
        (decimal_profit * probability)
        - (1 - probability)
    ) / decimal_profit

    quarter_kelly = max(0, full_kelly * 0.25)

    return min(quarter_kelly, max_fraction)


def get_paper_portfolio():
    with database() as connection:
        bets = connection.execute(
            """
            SELECT
                paper_bets.*,
                match_results.home_score,
                match_results.away_score,
                match_results.recorded_at AS result_recorded_at
            FROM paper_bets
            LEFT JOIN match_results
                ON match_results.fixture_id = paper_bets.fixture_id
            ORDER BY paper_bets.placed_at DESC, paper_bets.id DESC
            LIMIT 250
            """
        ).fetchall()

        return {
            "bankroll": _get_bankroll(connection),
            "bets": [_row_to_bet(row) for row in bets],
        }


def run_paper_bot(
    starting_bankroll,
    minimum_edge,
    stake_fraction,
    max_bets,
    include_match,
    include_totals,
    reset,
):
    if starting_bankroll <= 0:
        raise ValueError("Starting bankroll must be greater than zero")

    if stake_fraction <= 0:
        raise ValueError("Stake size must be greater than zero")

    if max_bets <= 0:
        raise ValueError("Max bets must be greater than zero")

    candidates = _build_candidates(
        minimum_edge,
        include_match,
        include_totals,
    )

    placed = []
    skipped_existing = 0
    skipped_bankroll = 0

    with database() as connection:
        if reset:
            connection.execute("DELETE FROM paper_bets")
            connection.execute(
                """
                INSERT OR REPLACE INTO paper_bankroll(
                    id,
                    starting_bankroll,
                    current_bankroll,
                    updated_at
                )
                VALUES (1, ?, ?, CURRENT_TIMESTAMP)
                """,
                (starting_bankroll, starting_bankroll),
            )
        else:
            existing = connection.execute(
                """
                SELECT current_bankroll
                FROM paper_bankroll
                WHERE id = 1
                """
            ).fetchone()

            if not existing:
                connection.execute(
                    """
                    INSERT INTO paper_bankroll(
                        id,
                        starting_bankroll,
                        current_bankroll
                    )
                    VALUES (1, ?, ?)
                    """,
                    (starting_bankroll, starting_bankroll),
                )

        existing_keys = {
            (
                row["fixture_id"],
                row["market"],
                row["selection"],
                row["line"],
            )
            for row in connection.execute(
                """
                SELECT fixture_id, market, selection, line
                FROM paper_bets
                WHERE status = 'open'
                """
            ).fetchall()
        }

        bankroll = connection.execute(
            """
            SELECT current_bankroll
            FROM paper_bankroll
            WHERE id = 1
            """
        ).fetchone()["current_bankroll"]

        for candidate in candidates:
            if len(placed) >= max_bets:
                break

            if _candidate_key(candidate) in existing_keys:
                skipped_existing += 1
                continue

            staking_fraction = _quarter_kelly_fraction(
                candidate,
                stake_fraction,
            )

            stake = round(bankroll * staking_fraction, 2)

            if stake <= 0 or stake > bankroll:
                skipped_bankroll += 1
                continue

            cursor = connection.execute(
                """
                INSERT INTO paper_bets(
                    fixture_id,
                    league,
                    kickoff,
                    home_team,
                    away_team,
                    market,
                    selection,
                    selection_label,
                    line,
                    bookmaker,
                    odds,
                    edge,
                    consensus_probability,
                    fair_odds,
                    stake
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate["fixture_id"],
                    candidate["league"],
                    candidate["kickoff"],
                    candidate["home_team"],
                    candidate["away_team"],
                    candidate["market"],
                    candidate["selection"],
                    candidate["selection_label"],
                    candidate["line"],
                    candidate["bookmaker"],
                    candidate["odds"],
                    candidate["edge"],
                    candidate["consensus_probability"],
                    candidate["fair_odds"],
                    stake,
                ),
            )

            bankroll = round(bankroll - stake, 2)
            connection.execute(
                """
                UPDATE paper_bankroll
                SET current_bankroll = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1
                """,
                (bankroll,),
            )

            placed.append(
                {
                    **candidate,
                    "id": cursor.lastrowid,
                    "stake": stake,
                    "status": "open",
                    "pnl": 0.0,
                    "placed_at": None,
                    "settled_at": None,
                    "home_score": None,
                    "away_score": None,
                    "result_recorded_at": None,
                }
            )

    portfolio = get_paper_portfolio()

    return {
        "placed": placed,
        "considered": len(candidates),
        "skipped_existing": skipped_existing,
        "skipped_bankroll": skipped_bankroll,
        "portfolio": portfolio,
    }


def reset_paper_bot(starting_bankroll):
    if starting_bankroll <= 0:
        raise ValueError("Starting bankroll must be greater than zero")

    with database() as connection:
        connection.execute("DELETE FROM paper_bets")
        connection.execute("DELETE FROM match_results")
        connection.execute(
            """
            INSERT OR REPLACE INTO paper_bankroll(
                id,
                starting_bankroll,
                current_bankroll,
                updated_at
            )
            VALUES (1, ?, ?, CURRENT_TIMESTAMP)
            """,
            (starting_bankroll, starting_bankroll),
        )

    return get_paper_portfolio()


def _settle_bet(bet, home_score, away_score):
    total_goals = home_score + away_score

    if bet["market"] == "match":
        if home_score > away_score:
            winning_selection = "home"
        elif away_score > home_score:
            winning_selection = "away"
        else:
            winning_selection = "draw"

        won = bet["selection"] == winning_selection
        status = "won" if won else "lost"
        returned = bet["stake"] * bet["odds"] if won else 0
    elif bet["market"] == "total":
        if bet["line"] is None:
            raise ValueError("Total bet is missing a goal line")

        if bet["line"] is not None and total_goals == bet["line"]:
            status = "void"
            returned = bet["stake"]
        else:
            won = (
                bet["selection"] == "over"
                and total_goals > bet["line"]
            ) or (
                bet["selection"] == "under"
                and total_goals < bet["line"]
            )
            status = "won" if won else "lost"
            returned = bet["stake"] * bet["odds"] if won else 0
    else:
        raise ValueError(f"Unsupported market: {bet['market']}")

    pnl = returned - bet["stake"]

    return status, round(returned, 2), round(pnl, 2)


def save_match_result(fixture_id, home_score, away_score):
    if home_score < 0 or away_score < 0:
        raise ValueError("Scores cannot be negative")

    with database() as connection:
        fixture = connection.execute(
            """
            SELECT fixture_id
            FROM fixtures
            WHERE fixture_id = ?
            """,
            (fixture_id,),
        ).fetchone()

        if not fixture:
            raise ValueError("Fixture not found")

        connection.execute(
            """
            INSERT OR REPLACE INTO match_results(
                fixture_id,
                home_score,
                away_score,
                recorded_at
            )
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (fixture_id, home_score, away_score),
        )

        open_bets = connection.execute(
            """
            SELECT *
            FROM paper_bets
            WHERE fixture_id = ?
                AND status = 'open'
            ORDER BY id
            """,
            (fixture_id,),
        ).fetchall()

        returned_total = 0.0

        for bet in open_bets:
            status, returned, pnl = _settle_bet(
                bet,
                home_score,
                away_score,
            )

            connection.execute(
                """
                UPDATE paper_bets
                SET status = ?,
                    pnl = ?,
                    settled_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, pnl, bet["id"]),
            )

            returned_total += returned

        if returned_total:
            connection.execute(
                """
                UPDATE paper_bankroll
                SET current_bankroll = ROUND(current_bankroll + ?, 2),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1
                """,
                (round(returned_total, 2),),
            )

    return {
        "settled_count": len(open_bets),
        "portfolio": get_paper_portfolio(),
    }
