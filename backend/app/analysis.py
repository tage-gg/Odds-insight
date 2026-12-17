"""Market probabilities in home, draw, away order. Inputs exclude the target."""
from statistics import mean

Odds = tuple[float, float, float]


def normalize_odds(odds: Odds) -> Odds:
    """Remove the overround proportionally for a single 1X2 market."""
    home, draw, away = (1 / price for price in odds)
    total = sum((home, draw, away))
    return home / total, draw / total, away / total


def consensus(references: list[Odds]) -> Odds | None:
    """Average complete references, rejecting markets with an anomalous best price."""
    if len(references) < 3:
        return None
    probabilities = [normalize_odds(row) for row in references]
    result = []
    for side in range(3):
        best = max(range(len(references)), key=lambda i: references[i][side])
        others = mean(row[side] for i, row in enumerate(probabilities) if i != best)
        probability_gap = others - probabilities[best][side]
        odds_gap = references[best][side] / (1 / others) - 1
        if probability_gap >= 0.08 and odds_gap >= 0.10:
            return None
        result.append(mean(row[side] for row in probabilities))
    return result[0], result[1], result[2]
