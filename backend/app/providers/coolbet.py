"""Coolbet football overview + price join, verified against a user-supplied HAR.

Only sports response fields are used; never replay HAR cookies or authorization.
Coverage is the observed six-category football overview, not the whole sportsbook.
"""
from datetime import datetime, timedelta, timezone
from math import isfinite
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

CATEGORY_URL = 'https://www.coolbet.com/s/sbgate/sports/fo-category/'
ODDS_URL = 'https://www.coolbet.com/s/sb-odds/odds/current/fo-line/'
PARAMS = dict(categoryId=62, country='NO', isMobile=0, language='en',
              layout='EUROPEAN', limit=6, matchTypeFilter='all')
MAX_MARKETS_PER_REQUEST = 60

class CoolbetMatch(BaseModel):
    """One confirmed open prematch football market, full time including stoppage time."""
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_strip_whitespace=True)
    event_id: str = Field(min_length=1, max_length=200)
    market_id: str = Field(min_length=1, max_length=200)
    league: str = Field(min_length=1, max_length=200)
    home_team: str = Field(min_length=1, max_length=200)
    away_team: str = Field(min_length=1, max_length=200)
    kickoff: AwareDatetime
    sport: Literal['football']
    period: Literal['full_time']
    status: Literal['open']
    live: Literal[False]
    home_odds: float = Field(gt=1, le=1000)
    draw_odds: float = Field(gt=1, le=1000)
    away_odds: float = Field(gt=1, le=1000)

    @model_validator(mode='after')
    def distinct_teams(self):
        if self.home_team.casefold() == self.away_team.casefold():
            raise ValueError('Home and away teams must differ')
        return self


def identifier(value):
    if type(value) is not int or value <= 0:
        raise ValueError('Invalid Coolbet ID')
    return value


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Missing Coolbet timezone')
    return parsed


def select_markets(payload, now):
    """Return verified upcoming full-time markets, rejecting malformed snapshots."""
    if not isinstance(payload, dict) or not isinstance(payload.get('categories'), list) or payload.get('filterUsed') != 'all':
        raise ValueError('Unknown Coolbet category format')
    selected, seen_events, seen_markets, seen_categories, skipped = [], set(), set(), set(), 0
    for category in payload['categories']:
        cid = identifier(category['id'])
        if cid in seen_categories or not isinstance(category.get('matches'), list):
            raise ValueError('Duplicate or malformed Coolbet category')
        seen_categories.add(cid)
        if category['sport_id'] != 1 or category['sport_icon'] != 'football':
            skipped += len(category['matches'])
            continue
        for event in category['matches']:
            eid = identifier(event['id'])
            if eid in seen_events:
                raise ValueError('Duplicate Coolbet event')
            seen_events.add(eid)
            kickoff = timestamp(event['match_start'])
            if (event['sport'] != 1 or event['sport_category'] != 62 or event['category_id'] != cid
                    or event['inplay'] is not False or event['status'] != 'OPEN'
                    or event['match_type'] is not None or not now < kickoff <= now + timedelta(days=180)
                    or not timestamp(event['betting_start']) <= now < timestamp(event['betting_end'])):
                skipped += 1
                continue
            markets = [m for m in event['markets'] if m['market_type_id'] == 81]
            if not markets:
                skipped += 1
                continue
            if len(markets) != 1:
                raise ValueError('Ambiguous Coolbet full-time market')
            market = markets[0]
            mid = identifier(market['id'])
            if mid in seen_markets:
                raise ValueError('Duplicate Coolbet market')
            seen_markets.add(mid)
            if (market['name'] != 'Match Result (1X2)' or market['raw_line'] != 0
                    or market['sequence'] is not None or market['view_type'] != 'simple'):
                raise ValueError('Unverified Coolbet market semantics')
            if market['status'] != 'OPEN':
                skipped += 1
                continue
            outcomes = market['outcomes']
            if len(outcomes) != 3 or {o['result_key'] for o in outcomes} != {'[Home]', 'Draw', '[Away]'}:
                raise ValueError('Incomplete Coolbet 1X2 market')
            ids = [identifier(o['id']) for o in outcomes]
            if len(set(ids)) != 3:
                raise ValueError('Duplicate Coolbet outcome')
            if any(o['status'] != 'OPEN' for o in outcomes):
                skipped += 1
                continue
            selected.append((category, event, market))
    return selected, skipped


def join_prices(selected, prices):
    if not isinstance(prices, dict):
        raise ValueError('Unknown Coolbet price format')
    matches, skipped = [], 0
    for category, event, market in selected:
        values, suspended = {}, False
        for outcome in market['outcomes']:
            price = prices.get(str(outcome['id']))
            if not isinstance(price, dict):
                raise ValueError('Incomplete Coolbet price snapshot')
            if (price['outcome_id'] != outcome['id'] or price['market_id'] != market['id']
                    or price['match_id'] != event['id']):
                raise ValueError('Mismatched Coolbet price IDs')
            if price['status'] != 'OPEN':
                suspended = True
                continue
            value = price['value']
            if type(value) not in (int, float) or not isfinite(value) or not 1 < value <= 1000:
                raise ValueError('Invalid Coolbet price')
            key = {'[Home]': 'home_odds', 'Draw': 'draw_odds', '[Away]': 'away_odds'}[outcome['result_key']]
            values[key] = value
        if suspended:
            skipped += 1
            continue
        matches.append(CoolbetMatch(event_id=str(event['id']), market_id=str(market['id']),
            league=category['name'], home_team=event['home_team_name'], away_team=event['away_team_name'],
            kickoff=timestamp(event['match_start']), sport='football', period='full_time', status='open', live=False,
            **values))
    return matches, skipped


def normalize_api(categories, prices, now=None):
    now = now or datetime.now(timezone.utc)
    selected, skipped = select_markets(categories, now)
    matches, skipped_prices = join_prices(selected, prices)
    return matches, skipped + skipped_prices


async def fetch_matches():
    from .coolbet_browser import collector
    return await collector.fetch()


async def close_browser():
    from .coolbet_browser import collector
    await collector.close()
