"""Gamma discovers soccer matches; CLOB supplies current full-time 1X2 asks.

Gamma metadata update times do not determine order-book freshness. Live fetches
use current CLOB asks after taker fees, with no fallback to Gamma prices.
"""
import asyncio
import json
import re
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from math import isfinite

import httpx
from .reddice import ReddiceQuote

URL = 'https://polymarket.com/sports/soccer/games'
API_URL = 'https://gamma-api.polymarket.com/events/keyset'
PAGE_SIZE = 100
MAX_PAGES = 100
BOOKS_URL = 'https://clob.polymarket.com/books'
BOOK_BATCH_SIZE = 100
MAX_BOOK_REQUESTS = 4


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


def event_details(event, now):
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
    sides, selections = set(), []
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
        selections.append((side, market))
    return home, away, league, kickoff, selections


def normalize_api(payload, now=None, *, book_prices=None):
    now = now or datetime.now(timezone.utc)
    if not isinstance(payload, list) or any(not isinstance(e, dict) for e in payload):
        raise ValueError('Unknown Polymarket response')
    quotes, skipped = [], 0
    for event in payload:
        try:
            home, away, league, kickoff, selections = event_details(event, now)
            names = {'home': home, 'away': away}
            batch, updates = [], []
            for side, market in selections:
                if book_prices is None:
                    updated = timestamp(market['updatedAt'])
                    priced_market = market
                else:
                    price, updated = book_prices[market['id']]
                    priced_market = dict(market, bestAsk=price)
                if not now - timedelta(minutes=5) < updated <= now:
                    raise ValueError('Stale price')
                updates.append(updated)
                slug = event['slug']
                if not re.fullmatch(r'[a-z0-9-]+', slug):
                    raise ValueError('Invalid event link')
                batch.append(PolymarketQuote(id=f"polymarket:{event['id']}:{market['id']}",
                    event_id=f"polymarket:{event['id']}", league=league, home_team=home, away_team=away,
                    kickoff=kickoff, market='1X2', selection='Uavgjort' if side == 'draw' else names[side],
                    decimal_odds=decimal_price(priced_market), observed_at=updated,
                    source_url='https://polymarket.com/event/' + slug))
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


async def fetch_book_prices(client, events):
    tokens = {}
    now = datetime.now(timezone.utc)
    for event in events:
        try:
            *_, selections = event_details(event, now)
            batch = []
            for _, market in selections:
                ids = json.loads(market['clobTokenIds'])
                if (len(ids) != 2 or len(set(ids)) != 2
                        or any(not isinstance(t, str) or not t.isdigit() for t in ids)):
                    raise ValueError('Invalid outcome token IDs')
                batch.append((ids[0], market['id']))  # event_details verifies Yes, No order.
            for token, mid in batch:
                if token in tokens and tokens[token] != mid:
                    raise ValueError('Conflicting outcome token')
                tokens[token] = mid
        except (KeyError, ValueError, TypeError, AttributeError, IndexError):
            continue
    semaphore = asyncio.Semaphore(MAX_BOOK_REQUESTS)

    async def fetch_batch(ids):
        async with semaphore:
            response = await client.post(BOOKS_URL, json=[{'token_id': t} for t in ids])
            response.raise_for_status()
            now = datetime.now(timezone.utc)
            # This is a newly requested order-book snapshot. A book's own timestamp
            # can describe its last change, not the time we observed its current asks.
            dated = parsedate_to_datetime(response.headers['date']) if 'date' in response.headers else now
            age = number(response.headers.get('age', 0))
            if age < 0:
                raise ValueError('Invalid cache age')
            observed = min(now, dated, now - timedelta(seconds=age))
            if now - observed >= timedelta(minutes=5):
                raise ValueError('Stale order-book response')
            books = response.json()
            if not isinstance(books, list):
                raise ValueError('Unknown order-book response')
            prices, seen = {}, set()
            for book in books:
                token = book['asset_id']
                if token not in ids or token in seen:
                    raise ValueError('Unexpected or duplicate order book')
                seen.add(token)
                asks = book['asks']
                if not isinstance(asks, list):
                    raise ValueError('Unknown asks')
                offers = []
                for ask in asks:
                    price, size = number(ask['price']), number(ask['size'])
                    if not 0 < price < 1 or size < 0:
                        raise ValueError('Invalid ask')
                    if size > 0:
                        offers.append(price)
                if offers:
                    prices[tokens[token]] = (min(offers), observed)
            # Missing/empty books have no available quote; never use Gamma as fallback.
            return prices

    ids = list(tokens)
    tasks = [asyncio.create_task(fetch_batch(ids[i:i + BOOK_BATCH_SIZE]))
             for i in range(0, len(ids), BOOK_BATCH_SIZE)]
    try:
        results = await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return {mid: quote for result in results for mid, quote in result.items()}


async def fetch_quotes():
    async def collect():
        events, seen = [], set()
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
                events.extend(payload)
                if cursor is None:
                    prices = await fetch_book_prices(client, events)
                    quotes, skipped = normalize_api(events, book_prices=prices)
                    if not quotes:
                        raise ValueError('No valid upcoming prices')
                    return quotes, skipped
            raise ValueError('Pagination limit exceeded')
    try:
        return await asyncio.wait_for(collect(), timeout=180)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, asyncio.TimeoutError) as error:
        raise RuntimeError('Polymarket-henting feilet eller manglet gyldige fulltid 1X2-priser. Tidligere odds er beholdt.') from error
