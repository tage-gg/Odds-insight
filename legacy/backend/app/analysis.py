from math import exp, sqrt
from statistics import mean

from .models import (
    BookmakerOdds,
    FixtureAnalysis,
    OutcomeAnalysis,
    TotalOutcomeAnalysis,
)


def normalize_odds(home, draw, away):
    raw = [
        1 / home,
        1 / draw,
        1 / away,
    ]

    total = sum(raw)

    return (
        raw[0] / total,
        raw[1] / total,
        raw[2] / total,
        total,
    )


def normalize_two_way(over_odds, under_odds):
    raw_over = 1 / over_odds
    raw_under = 1 / under_odds

    total = raw_over + raw_under

    return (
        raw_over / total,
        raw_under / total,
        total,
    )


def agreement_confidence(rows):
    if not rows:
        return 0.0

    if len(rows) == 1:
        return 0.50

    dimensions = len(rows[0])
    variances = []

    for index in range(dimensions):
        values = [row[index] for row in rows]
        average = mean(values)

        variance = mean(
            (value - average) ** 2
            for value in values
        )

        variances.append(variance)

    rmse = sqrt(mean(variances))

    base = 1 - min(rmse / 0.08, 1)
    bonus = min(len(rows) / 12, 1) * 0.10

    return max(
        0,
        min(base * 0.90 + bonus, 1),
    )


def _consensus_excluding(
    probabilities,
    exclude_index,
    outcome_index,
):
    other_probabilities = [
        probability[outcome_index]
        for index, probability in enumerate(probabilities)
        if index != exclude_index
    ]

    if not other_probabilities:
        return probabilities[exclude_index][outcome_index]

    return mean(other_probabilities)


def _poisson_probability_over_2_5(goal_expectation):
    probability_zero_to_two = exp(-goal_expectation) * (
        1
        + goal_expectation
        + (goal_expectation**2) / 2
    )

    return 1 - probability_zero_to_two


def expected_goals_from_over_2_5_probability(
    over_probability,
):
    """
    Estimates the Poisson mean that produces the supplied
    probability of more than 2.5 total goals.

    This is a market-based expected total-goals estimate,
    not a true shot-based xG model.
    """

    target = max(
        0.0001,
        min(over_probability, 0.9999),
    )

    low = 0.05
    high = 8.0

    for _ in range(80):
        midpoint = (low + high) / 2
        probability = _poisson_probability_over_2_5(
            midpoint
        )

        if probability < target:
            low = midpoint
        else:
            high = midpoint

    return (low + high) / 2


def _total_assessment(
    edge,
    probability,
    bookmaker_count,
    confidence,
):
    if bookmaker_count < 2:
        return "For lite markedsdata"

    if confidence < 0.65:
        return "Lav markedsenighet"

    if edge >= 0.05:
        return "Sterk mulig value"

    if edge >= 0.03:
        return "Mulig value"

    if edge > 0:
        return "Svak mulig fordel"

    if probability >= 0.50:
        return "Sannsynlig, men ikke value"

    return "Ikke spillbar"


def _analyse_match_outcomes(
    odds_rows,
    probabilities,
):
    consensus = [
        mean(row[index] for row in probabilities)
        for index in range(3)
    ]

    labels = ["home", "draw", "away"]
    keys = ["home_odds", "draw_odds", "away_odds"]

    outcomes = []

    for index, label in enumerate(labels):
        best_index, best_row = max(
            enumerate(odds_rows),
            key=lambda item: item[1][keys[index]],
        )

        consensus_probability = consensus[index]
        offered_odds = best_row[keys[index]]

        best_bookmaker_probability = probabilities[
            best_index
        ][index]

        market_without_best = _consensus_excluding(
            probabilities,
            best_index,
            index,
        )

        probability_gap = (
            market_without_best
            - best_bookmaker_probability
        )

        if market_without_best > 0:
            market_fair_odds = 1 / market_without_best
            odds_gap = (
                offered_odds / market_fair_odds
            ) - 1
        else:
            odds_gap = 0

        anomaly = False
        anomaly_reason = None

        if (
            len(odds_rows) >= 3
            and probability_gap >= 0.08
            and odds_gap >= 0.10
        ):
            anomaly = True
            anomaly_reason = (
                "Denne bookmakeren tilbyr betydelig høyere "
                "odds enn resten av markedet. Kontroller oddsen "
                "manuelt før du stoler på beregningen."
            )

        outcomes.append(
            OutcomeAnalysis(
                outcome=label,
                consensus_probability=consensus_probability,
                fair_odds=1 / consensus_probability,
                best_odds=offered_odds,
                best_bookmaker=best_row["bookmaker"],
                edge=(
                    consensus_probability
                    * offered_odds
                    - 1
                ),
                anomaly=anomaly,
                anomaly_reason=anomaly_reason,
            )
        )

    return outcomes


def _analyse_totals(odds_rows):
    total_rows = []

    for row in odds_rows:
        total_line = row.get("total_line")
        over_odds = row.get("over_odds")
        under_odds = row.get("under_odds")

        if (
            total_line is None
            or over_odds is None
            or under_odds is None
        ):
            continue

        if over_odds <= 1 or under_odds <= 1:
            continue

        over_probability, under_probability, overround = (
            normalize_two_way(
                over_odds,
                under_odds,
            )
        )

        total_rows.append(
            {
                "bookmaker": row["bookmaker"],
                "line": float(total_line),
                "over_odds": float(over_odds),
                "under_odds": float(under_odds),
                "over_probability": over_probability,
                "under_probability": under_probability,
                "overround": overround,
            }
        )

    if not total_rows:
        return [], None, None, 0

    # Normalt er alle linjene 2.5 fordi provideren filtrerer
    # på denne linjen. Vi bruker likevel den vanligste linjen.
    lines = [row["line"] for row in total_rows]

    selected_line = max(
        set(lines),
        key=lines.count,
    )

    selected_rows = [
        row
        for row in total_rows
        if abs(row["line"] - selected_line) < 0.001
    ]

    probability_rows = [
        (
            row["over_probability"],
            row["under_probability"],
        )
        for row in selected_rows
    ]

    totals_confidence = agreement_confidence(
        probability_rows
    )

    consensus_over = mean(
        row["over_probability"]
        for row in selected_rows
    )

    consensus_under = mean(
        row["under_probability"]
        for row in selected_rows
    )

    market_expected_goals = None

    if abs(selected_line - 2.5) < 0.001:
        market_expected_goals = (
            expected_goals_from_over_2_5_probability(
                consensus_over
            )
        )

    results = []

    total_outcomes = [
        (
            "over",
            "over_odds",
            "over_probability",
            consensus_over,
        ),
        (
            "under",
            "under_odds",
            "under_probability",
            consensus_under,
        ),
    ]

    for (
        label,
        odds_key,
        probability_key,
        consensus_probability,
    ) in total_outcomes:
        best_index, best_row = max(
            enumerate(selected_rows),
            key=lambda item: item[1][odds_key],
        )

        best_odds = best_row[odds_key]
        best_probability = best_row[probability_key]

        probabilities_without_best = [
            row[probability_key]
            for index, row in enumerate(selected_rows)
            if index != best_index
        ]

        if probabilities_without_best:
            market_without_best = mean(
                probabilities_without_best
            )
        else:
            market_without_best = best_probability

        probability_gap = (
            market_without_best - best_probability
        )

        if market_without_best > 0:
            odds_gap = (
                best_odds
                / (1 / market_without_best)
                - 1
            )
        else:
            odds_gap = 0

        anomaly = False
        anomaly_reason = None

        if (
            len(selected_rows) >= 3
            and probability_gap >= 0.08
            and odds_gap >= 0.10
        ):
            anomaly = True
            anomaly_reason = (
                "Denne totaloddsen er betydelig høyere enn "
                "resten av markedet. Kontroller at linjen og "
                "oddsen er riktig."
            )

        edge = (
            consensus_probability
            * best_odds
            - 1
        )

        results.append(
            TotalOutcomeAnalysis(
                outcome=label,
                line=selected_line,
                consensus_probability=consensus_probability,
                fair_odds=1 / consensus_probability,
                best_odds=best_odds,
                best_bookmaker=best_row["bookmaker"],
                edge=edge,
                likely=consensus_probability >= 0.50,
                assessment=_total_assessment(
                    edge=edge,
                    probability=consensus_probability,
                    bookmaker_count=len(selected_rows),
                    confidence=totals_confidence,
                ),
                anomaly=anomaly,
                anomaly_reason=anomaly_reason,
            )
        )

    return (
        results,
        totals_confidence,
        market_expected_goals,
        len(selected_rows),
    )


def analyse_fixture(fixture, odds_rows):
    normalized_bookmakers = []
    match_probabilities = []

    for row in odds_rows:
        (
            home_probability,
            draw_probability,
            away_probability,
            overround,
        ) = normalize_odds(
            row["home_odds"],
            row["draw_odds"],
            row["away_odds"],
        )

        match_probabilities.append(
            (
                home_probability,
                draw_probability,
                away_probability,
            )
        )

        total_line = row.get("total_line")
        over_odds = row.get("over_odds")
        under_odds = row.get("under_odds")

        totals_overround = None
        normalized_over_probability = None
        normalized_under_probability = None

        if (
            total_line is not None
            and over_odds is not None
            and under_odds is not None
            and over_odds > 1
            and under_odds > 1
        ):
            (
                normalized_over_probability,
                normalized_under_probability,
                totals_overround,
            ) = normalize_two_way(
                over_odds,
                under_odds,
            )

        normalized_bookmakers.append(
            BookmakerOdds(
                bookmaker=row["bookmaker"],
                home_odds=row["home_odds"],
                draw_odds=row["draw_odds"],
                away_odds=row["away_odds"],
                overround=overround,
                normalized_home_probability=home_probability,
                normalized_draw_probability=draw_probability,
                normalized_away_probability=away_probability,
                total_line=total_line,
                over_odds=over_odds,
                under_odds=under_odds,
                totals_overround=totals_overround,
                normalized_over_probability=(
                    normalized_over_probability
                ),
                normalized_under_probability=(
                    normalized_under_probability
                ),
            )
        )

    match_outcomes = _analyse_match_outcomes(
        odds_rows,
        match_probabilities,
    )

    (
        total_outcomes,
        totals_confidence,
        market_expected_goals,
        totals_bookmaker_count,
    ) = _analyse_totals(odds_rows)

    return FixtureAnalysis(
        **fixture,
        bookmaker_count=len(odds_rows),
        totals_bookmaker_count=totals_bookmaker_count,
        confidence=agreement_confidence(
            match_probabilities
        ),
        totals_confidence=totals_confidence,
        market_expected_goals=market_expected_goals,
        outcomes=match_outcomes,
        totals=total_outcomes,
        bookmakers=normalized_bookmakers,
    )
