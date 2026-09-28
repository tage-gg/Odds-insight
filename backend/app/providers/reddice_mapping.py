"""Map scraped RedDice prices to unique reference fixtures, never fuzzy-match teams."""
import re
import unicodedata
from datetime import datetime

from .reddice import ReddiceQuote
from ..target_quotes import TargetQuote

# Explicit language aliases; preserve gender, age and reserve-team qualifiers.
ALIASES = {
    'norge': 'norway', 'danmark': 'denmark', 'tyrkia': 'turkey',
    'frankrike': 'france', 'sverige': 'sweden', 'tyskland': 'germany',
    'spania': 'spain', 'italia': 'italy', 'nederland': 'netherlands',
}


def team_key(name):
    key = ' '.join(unicodedata.normalize('NFKC', name).casefold().split())
    return ALIASES.get(key, key)


def map_quotes(raw_rows, fixtures, *, bookmaker_id='reddice', source_reference='reddice:public-overview'):
    index = {}
    for fixture in fixtures.values():
        try:
            kickoff = datetime.fromisoformat(fixture['kickoff'].replace('Z', '+00:00'))
            key = (team_key(fixture['home_team']), team_key(fixture['away_team']), kickoff)
            index.setdefault(key, []).append(fixture)
        except (ValueError, TypeError):
            continue
    result = []
    for row in raw_rows:
        try:
            quote = ReddiceQuote.model_validate_json(row['payload'])
            matches = index.get((team_key(quote.home_team), team_key(quote.away_team), quote.kickoff), [])
            if len(matches) != 1:
                continue
            fixture = matches[0]
            line = None
            if quote.market == '1X2':
                outcome = {quote.home_team: 'home', 'Uavgjort': 'draw', quote.away_team: 'away'}.get(quote.selection)
                market = 'h2h'
            elif quote.market == 'Totalt':
                match = re.fullmatch(r'(Over|Under) (\d+\.5)', quote.selection)
                if not match:
                    continue
                outcome, line = match[1].lower(), float(match[2])
                market = 'totals'
            else:
                continue
            result.append(TargetQuote(bookmaker_id=bookmaker_id, fixture_id=fixture['fixture_id'],
                home_team=fixture['home_team'], away_team=fixture['away_team'], kickoff=quote.kickoff,
                market=market, outcome=outcome, line=line, decimal_odds=quote.decimal_odds,
                observed_at=quote.observed_at, source_reference=source_reference))
        except (ValueError, KeyError, TypeError):
            continue
    return result
