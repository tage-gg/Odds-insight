"""Public RedDice/Altenar football prices."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from ..models import MarketQuote

URL = 'https://www.reddice.com/no/sports/odds'
API_URL = 'https://sb2frontend-altenar2.biahosted.com/api/widget/GetEvents'
OSLO = ZoneInfo('Europe/Oslo')


class ReddiceQuote(MarketQuote):
    source_url: str = URL


def normalize_api(payload, now=None):
    """Join the observed Altenar tables; accept verified full-time football 1X2 only."""
    now = now or datetime.now(timezone.utc)
    tables = {}
    for key in ('events', 'markets', 'odds', 'sports', 'champs', 'competitors'):
        rows = payload.get(key) if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError('Ukjent RedDice API-format')
        table = {}
        for row in rows:
            if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] in table:
                raise ValueError('Ugyldige eller dupliserte API-ID-er')
            table[row['id']] = row
        tables[key] = table
    quotes, skipped = {}, 0
    for event in tables['events'].values():
        before = len(quotes)
        try:
            sport = tables['sports'][event['sportId']]
            if sport.get('iconName') != 'soccer' or event.get('status') != 0 or event.get('liveTime') or event.get('isParlay') is not False:
                raise ValueError('Not pre-match football')
            kickoff = datetime.fromisoformat(event['startDate'].replace('Z', '+00:00'))
            if kickoff.tzinfo is None or not now < kickoff <= now + timedelta(days=180):
                raise ValueError('Not upcoming')
            home_id, away_id = event['competitorIds']
            home, away = [tables['competitors'][key]['name'] for key in (home_id, away_id)]
            league = tables['champs'][event['champId']]['name']
            if home_id == away_id or home == away or not all(isinstance(v, str) and v.strip() for v in (home, away, league)):
                raise ValueError('Invalid teams or league')
            for market_id in event['marketIds']:
                market = tables['markets'].get(market_id, {})
                if market.get('typeId') != 1 or market.get('sportMarketId') != 70472 or market.get('name', '').lower() != '1x2':
                    continue
                # Require all three active selections. Missing/suspended outcomes invalidate the market.
                odd_ids = market.get('oddIds', [])
                if len(odd_ids) != 3 or len(set(odd_ids)) != 3:
                    continue
                outcomes = [tables['odds'].get(key, {}) for key in odd_ids]
                if {odd.get('typeId') for odd in outcomes} != {1, 2, 3}:
                    continue
                if any(odd.get('oddStatus') != 0 for odd in outcomes):
                    continue
                market_quotes = []
                for odd in outcomes:
                    kind = odd['typeId']
                    if odd.get('name') != {1: '1', 2: 'Uavgjort', 3: '2'}[kind]:
                        raise ValueError('Unknown selection')
                    if kind != 2 and odd.get('competitorId') != {1: home_id, 3: away_id}[kind]:
                        raise ValueError('Mismatched competitor')
                    if type(odd.get('price')) not in (int, float):
                        raise ValueError('Invalid price')
                    market_quotes.append(ReddiceQuote(
                        id=f"api:{event['id']}:{market_id}:{odd['id']}", event_id=f"api:{event['id']}",
                        league=league, home_team=home, away_team=away, kickoff=kickoff,
                        market='1X2', selection={1: home, 2: 'Uavgjort', 3: away}[kind],
                        decimal_odds=odd['price'], observed_at=now))
                quotes.update((quote.id, quote) for quote in market_quotes)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        if len(quotes) == before:
            skipped += 1
    return list(quotes.values()), skipped


async def fetch_quotes():
    # GetTopEvents is a curated shortlist (often only eight matches).
    # GetEvents without league/date/page filters returns the football overview
    # across available leagues; timePeriod=0 includes all upcoming dates.
    now = datetime.now(timezone.utc)
    params = dict(culture='no-NO', timezoneOffset=-int(now.astimezone(OSLO).utcoffset().total_seconds() / 60),
                  integration='reddice', deviceType=1, numFormat='en-GB', countryCode='NO',
                  sportId=66, timePeriod=0)
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(API_URL, params=params)
            response.raise_for_status()
        payload = response.json()
        # The observed overview is unpaginated (pageCount=0). Do not silently
        # replace broad coverage with one page if the provider changes this.
        if isinstance(payload, dict) and payload.get('pageCount', 0) != 0:
            raise ValueError('Unexpected paginated RedDice overview')
        quotes, skipped = normalize_api(payload)
    except httpx.HTTPStatusError as error:
        raise RuntimeError(f'RedDice API svarte HTTP {error.response.status_code}. Tidligere lagrede odds er beholdt.') from error
    except httpx.RequestError as error:
        raise RuntimeError('RedDice API kunne ikke nås. Tidligere lagrede odds er beholdt.') from error
    except ValueError as error:
        raise RuntimeError('Ukjent eller ugyldig svar fra RedDice API. Tidligere lagrede odds er beholdt.') from error
    if not quotes:
        raise RuntimeError('RedDice API returnerte ingen gyldige kommende fotballodds. Tidligere lagrede odds er beholdt.')
    return quotes, skipped
