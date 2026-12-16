"""One best qualifying 1X2 outcome per fixture and source, from this round only."""
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256

from .analysis import normalize_odds, _analyse_match_outcomes
from .team_names import team_key
from .event_links import event_link
from .bookmakers import BOOKMAKERS

MAX_AGE = timedelta(seconds=90)


def shortlist(snapshots, now, commission=None):
    matches = defaultdict(lambda: defaultdict(list))
    for source, quotes in snapshots.items():
        for q in quotes:
            if q.market == '1X2' and q.kickoff > now and now - MAX_AGE < q.observed_at <= now:
                key = team_key(q.home_team), team_key(q.away_team), q.kickoff
                if key[0] and key[1] and key[0] != key[1]:
                    matches[key][source].append(q)

    result = defaultdict(list)
    for key, books in matches.items():
        if len(books) < 4:
            continue
        markets = {}
        for source, group in books.items():
            first = group[0]
            if len(group) != 3 or len({(q.event_id, q.observed_at, q.home_team, q.away_team) for q in group}) != 1:
                continue
            by_name = {q.selection: q for q in group}
            labels = (first.home_team, 'Uavgjort', first.away_team)
            if len(by_name) == 3 and set(by_name) == set(labels):
                markets[source] = [by_name[label] for label in labels]
        if len(markets) < 4:
            continue
        expires = min(key[2], min(group[0].observed_at for group in markets.values()) + MAX_AGE)
        for target, offers in markets.items():
            rows, probabilities = [], []
            for name, group in markets.items():
                if name != target:
                    h, d, a = (q.decimal_odds for q in group)
                    rows.append(dict(bookmaker=name, home_odds=h, draw_odds=d, away_odds=a))
                    probabilities.append(normalize_odds(h, d, a)[:3])
            outcomes = _analyse_match_outcomes(rows, probabilities)
            if any(o.anomaly for o in outcomes):
                continue
            best = None
            for q, outcome in zip(offers, outcomes):
                fee = (commission or 0) if target == 'betfair' else 0
                edge = outcome.consensus_probability * (1 + (q.decimal_odds - 1) * (1 - fee)) - 1
                if 0 < edge <= .20 and (best is None or edge > best['edge']):
                    identity = (target, q.id, q.observed_at, q.decimal_odds, key, edge)
                    best = dict(id=sha256(repr(identity).encode()).hexdigest(), source=target,
                                quote_id=q.id, home=q.home_team, away=q.away_team, kickoff=q.kickoff,
                                link=event_link(target, q) if target in BOOKMAKERS else None,
                                selection=q.selection, odds=q.decimal_odds, edge=edge,
                                references=len(rows), expires=expires)
            if best:
                result[target].append(best)
    return {name: sorted(items, key=lambda item: -item['edge']) for name, items in result.items()}
