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
