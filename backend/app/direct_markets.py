"""Build match identities and comparison markets from bookmaker snapshots."""
import hashlib
from collections import defaultdict

from .bookmakers import BOOKMAKERS, reference_family
from .providers.reddice import ReddiceQuote
from .providers.reddice_mapping import team_key


def fixture_key(home, away, kickoff):
    return team_key(home), team_key(away), kickoff


def add_direct_fixtures(fixtures, raw_rows, parse_time):
    index = defaultdict(list)
    for fixture in fixtures.values():
        index[fixture_key(fixture['home_team'], fixture['away_team'], parse_time(fixture['kickoff']))].append(fixture)
    parsed = []
    direct_metadata = {}
    for row in raw_rows:
        try:
            quote = ReddiceQuote.model_validate_json(row['payload'])
        except ValueError:
            continue
        parsed.append(quote)
        key = fixture_key(quote.home_team, quote.away_team, quote.kickoff)
        previous = direct_metadata.get(key)
        if previous is None or quote.observed_at > previous.observed_at:
            direct_metadata[key] = quote
        if key not in index:
            identity = 'direct:' + hashlib.sha256(repr(key).encode()).hexdigest()[:24]
            fixture = dict(fixture_id=identity, league=quote.league, home_team=quote.home_team,
                           away_team=quote.away_team, kickoff=quote.kickoff.isoformat())
            fixtures[identity] = fixture
            index[key].append(fixture)
    # Display metadata comes from the bookmaker, even when cached reference IDs match.
    for key, quote in direct_metadata.items():
        if len(index[key]) == 1:
            index[key][0].update(league=quote.league, home_team=quote.home_team, away_team=quote.away_team)
    return parsed


def comparison_rows(quotes):
    """Only complete three-way snapshots may serve as direct references."""
    groups = defaultdict(dict)
    for quote in quotes:
        if quote.market == 'h2h':
            groups[(quote.fixture_id, quote.bookmaker_id, quote.observed_at)][quote.outcome] = quote
    result = defaultdict(dict)
    for (fixture_id, book, observed), outcomes in groups.items():
        if set(outcomes) != {'home', 'draw', 'away'}:
            continue
        family = reference_family(BOOKMAKERS[book]['name'])
        row = dict(bookmaker=BOOKMAKERS[book]['name'], captured_at=observed.isoformat(),
                   quote_updated_at=observed.isoformat(), direct=True,
                   **{f'{outcome}_odds': quote.decimal_odds for outcome, quote in outcomes.items()})
        old = result[fixture_id].get(family)
        if old is None or row['captured_at'] > old['captured_at']:
            result[fixture_id][family] = row
    return result


def reference_snapshot_rows(raw_rows, fixtures, now, *, name, max_age, include_expired=False):
    """Map reference-only snapshots without ever constructing placement candidates."""
    from datetime import datetime

    index = defaultdict(list)
    for fixture in fixtures.values():
        key = fixture_key(fixture['home_team'], fixture['away_team'],
                          datetime.fromisoformat(fixture['kickoff'].replace('Z', '+00:00')))
        index[key].append(fixture['fixture_id'])
    groups, parsed = defaultdict(list), []
    for row in raw_rows:
        try:
            quote = ReddiceQuote.model_validate_json(row['payload'])
        except ValueError:
            continue
        parsed.append(quote)
        if (quote.market != '1X2' or quote.kickoff <= now or quote.observed_at > now
                or (not include_expired and now - quote.observed_at >= max_age)):
            continue
        key = fixture_key(quote.home_team, quote.away_team, quote.kickoff)
        if len(index[key]) == 1:
            groups[(index[key][0], quote.event_id, quote.observed_at)].append(quote)
    result = defaultdict(dict)
    family = reference_family(name)
    for (fixture_id, _, observed), batch in groups.items():
        first = batch[0]
        labels = {first.home_team: 'home', 'Uavgjort': 'draw', first.away_team: 'away'}
        if len(batch) != 3 or {q.selection for q in batch} != set(labels):
            continue
        row = dict(bookmaker=name, captured_at=observed.isoformat(),
                   quote_updated_at=observed.isoformat(), direct=True, reference_max_age_seconds=max_age.total_seconds(),
                   **{labels[q.selection] + '_odds': q.decimal_odds for q in batch})
        old = result[fixture_id].get(family)
        if old is None or row['quote_updated_at'] > old['quote_updated_at']:
            result[fixture_id][family] = row
    return result, parsed
