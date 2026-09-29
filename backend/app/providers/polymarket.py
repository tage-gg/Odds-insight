"""Public Gamma soccer feed: complete full-time 1X2, ask prices after taker fees.

Gamma's outcomePrices are midpoints/last trades, NOT available purchase prices.
Keep the upstream update time so cached API responses cannot renew old quotes.
"""
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from math import isfinite

import httpx
from .reddice import ReddiceQuote

URL = 'https://polymarket.com/sports/soccer/games'
API_URL = 'https://gamma-api.polymarket.com/events/keyset'
PAGE_SIZE = 100
MAX_PAGES = 100


class PolymarketQuote(ReddiceQuote):
    source_url: str = URL


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Missing timezone')
    return result


def number(value):
    if isinstance(value, bool):
        raise ValueError('Boolean price')
    result = float(value)
    if not isfinite(result):
        raise ValueError('Non-finite price')
    return result


def decimal_price(market):
    price = number(market['bestAsk'])
    if not 0 < price < 1:
        raise ValueError('No available ask')
    if market['feesEnabled'] is False:
        fee = 0
    elif market['feesEnabled'] is True:
        schedule = market['feeSchedule']
        rate = number(schedule['rate'])
        if schedule['exponent'] != 1 or not 0 <= rate <= 1:
            raise ValueError('Unknown fee schedule')
        fee = rate * price * (1 - price)
    else:
        raise ValueError('Unknown fee status')
    return 1 / (price + fee)


def normalize_api(payload, now=None):
    now = now or datetime.now(timezone.utc)
    if not isinstance(payload, list) or any(not isinstance(e, dict) for e in payload):
        raise ValueError('Unknown Polymarket response')
    quotes, skipped = [], 0
    for event in payload:
        try:
            if (event['active'] is not True or event['closed'] is not False
                    or event['archived'] is not False or event.get('live') is True
                    or event.get('ended') is True or 'soccer' not in {t['slug'] for t in event['tags']}):
                raise ValueError('Not upcoming soccer')
            kickoff = timestamp(event['startTime'])
            if not now < kickoff <= now + timedelta(days=180):
                raise ValueError('Not upcoming')
            teams = event['teams']
            if len(teams) != 2 or {t['ordering'] for t in teams} != {'home', 'away'}:
                raise ValueError('Ambiguous teams')
            names = {t['ordering']: t['name'] for t in teams}
            home, away = names['home'], names['away']
            league = event['series'][0]['title']
            if (not all(isinstance(v, str) and v.strip() for v in (home, away, league))
                    or home == away or len(event['series']) != 1):
                raise ValueError('Invalid match')
            markets = [m for m in event['markets'] if m.get('sportsMarketType') == 'moneyline']
            if len(markets) != 3 or len({m['id'] for m in markets}) != 3:
                raise ValueError('Incomplete 1X2')
            sides, batch, updates = set(), [], []
            for market in markets:
                metadata = market['marketMetadata']
                side = metadata['opticOddsSelectionLine']
                if (metadata['opticOddsMarketId'] != 'moneyline_3-way' or side not in ('home', 'draw', 'away')
                        or side in sides or metadata['opticOddsSelection'] != {'home': home, 'away': away, 'draw': 'Draw'}[side]
                        or market['active'] is not True or market['closed'] is not False
                        or market['archived'] is not False or market['acceptingOrders'] is not True
                        or market['enableOrderBook'] is not True
                        or json.loads(market['outcomes']) != ['Yes', 'No']
                        or timestamp(market['gameStartTime']) != kickoff
                        or 'first 90 minutes of regular play plus stoppage time' not in market['description']):
                    raise ValueError('Not open standard full-time market')
                sides.add(side)
                updated = timestamp(market['updatedAt'])
                if not now - timedelta(minutes=5) < updated <= now:
                    raise ValueError('Stale price')
                updates.append(updated)
                slug = event['slug']
                if not re.fullmatch(r'[a-z0-9-]+', slug):
                    raise ValueError('Invalid event link')
                batch.append(PolymarketQuote(id=f"polymarket:{event['id']}:{market['id']}",
                    event_id=f"polymarket:{event['id']}", league=league, home_team=home, away_team=away,
                    kickoff=kickoff, market='1X2', selection='Uavgjort' if side == 'draw' else names[side],
                    decimal_odds=decimal_price(market), observed_at=updated,
                    source_url='https://polymarket.com/event/' + slug))
            # A single conservative timestamp keeps the complete reference market together.
            quotes.extend(q.model_copy(update={'observed_at': min(updates)}) for q in batch)
        except (KeyError, ValueError, TypeError, AttributeError, IndexError, OverflowError):
            skipped += 1
    return quotes, skipped


async def request_payload(client, cursor):
    response = await client.get(API_URL, params={
        'tag_slug': 'soccer', 'active': 'true', 'closed': 'false',
        'limit': PAGE_SIZE, 'order': 'id', 'ascending': 'true',
        **({'after_cursor': cursor} if cursor else {}),
    })
    response.raise_for_status()
    return response.json()


async def fetch_quotes():
    async def collect():
        quotes, skipped, seen = [], 0, set()
        cursor, cursors = None, set()
        async with httpx.AsyncClient(timeout=30, headers={'Cache-Control': 'no-cache'}) as client:
            for page in range(MAX_PAGES):
                response = await request_payload(client, cursor)
                payload = response["events"]
                cursor = response.get("next_cursor")
                if cursor is not None:
                    if not isinstance(cursor, str) or not cursor or cursor in cursors:
                        raise ValueError("Repeated or invalid cursor")
                    cursors.add(cursor)
                if not isinstance(payload, list) or len(payload) > PAGE_SIZE:
                    raise ValueError('Invalid page')
                ids = [e['id'] for e in payload]
                if len(set(ids)) != len(ids) or seen.intersection(ids):
                    raise ValueError('Repeated pagination')
                seen.update(ids)
                batch, ignored = normalize_api(payload)
                quotes.extend(batch)
                skipped += ignored
                if cursor is None:
                    if not quotes:
                        raise ValueError('No valid upcoming prices')
                    return quotes, skipped
            raise ValueError('Pagination limit exceeded')
    try:
        return await asyncio.wait_for(collect(), timeout=180)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, asyncio.TimeoutError) as error:
        raise RuntimeError('Polymarket-henting feilet eller manglet gyldige fulltid 1X2-priser. Tidligere odds er beholdt.') from error
