"""Read-only Betfair Exchange TLS stream, upcoming soccer MATCH_ODDS."""
import asyncio
import json
import math
import os
import ssl
from datetime import datetime, timedelta, timezone

import certifi
import httpx

from .reddice import ReddiceQuote

URL = 'https://www.betfair.com/exchange/plus/football'
REFERENCE_MAX_AGE = timedelta(seconds=30)
CATALOGUE_URL = 'https://api.betfair.com/exchange/betting/rest/v1.0/listMarketCatalogue/'


class BetfairError(RuntimeError):
    """Sanitized user-facing configuration/protocol error."""


def credentials():
    return os.getenv('BETFAIR_APP_KEY', '').strip(), os.getenv('BETFAIR_SESSION_TOKEN', '').strip()


def utcnow():
    return datetime.now(timezone.utc)


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Missing timezone')
    return result


async def catalogue(key, token):
    now = utcnow()
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(CATALOGUE_URL,
            headers={'X-Application': key, 'X-Authentication': token}, json={
                'filter': {'eventTypeIds': ['1'], 'marketTypeCodes': ['MATCH_ODDS'],
                           'marketStartTime': {'from': now.isoformat(), 'to': (now + timedelta(days=7)).isoformat()}},
                'marketProjection': ['EVENT', 'COMPETITION', 'RUNNER_DESCRIPTION', 'MARKET_START_TIME'],
                'sort': 'FIRST_TO_START', 'maxResults': 1000, 'locale': 'en'})
        response.raise_for_status()
        rows = response.json()
    if not isinstance(rows, list):
        raise ValueError('Invalid catalogue')
    result = {}
    for row in rows:
        try:
            home, away = row['event']['name'].split(' v ')
            runners = row['runners']
            labels = {home: home, away: away, 'The Draw': 'Uavgjort'}
            if not home or not away or home == away or len(runners) != 3 or {r['runnerName'] for r in runners} != set(labels):
                continue
            selections = {r['selectionId']: labels[r['runnerName']] for r in runners}
            if len(selections) != 3 or any(r.get('handicap', 0) != 0 for r in runners):
                continue
            kickoff = timestamp(row['marketStartTime'])
            if kickoff <= now:
                continue
            result[row['marketId']] = dict(home=home, away=away, kickoff=kickoff,
                league=row.get('competition', {}).get('name') or 'Betfair football', selections=selections)
        except (KeyError, ValueError, TypeError):
            continue
    return result


class MarketCache:
    def __init__(self, metadata):
        self.metadata = metadata
        self.markets = {}
        self.ready = False
        self.last_publish = None

    def apply(self, message, now=None):
        now = now or utcnow()
        if message.get('conflateMs', 0) > 1000:
            raise BetfairError('Betfair leverer forsinket data. En Live Application Key med strømtilgang kreves.')
        if message.get('segmentType'):
            raise ValueError('Unexpected segmented stream')
        if message.get('status') == 503:
            raise ValueError('Stream unreliable')
        published = datetime.fromtimestamp(message['pt'] / 1000, timezone.utc)
        if not now - REFERENCE_MAX_AGE < published <= now or (self.last_publish and published < self.last_publish):
            raise ValueError('Stale or out-of-order stream')
        self.last_publish = published
        if message.get('ct') == 'SUB_IMAGE':
            self.markets.clear()
            self.ready = True
        for change in message.get('mc', []):
            mid = change['id']
            if mid not in self.metadata:
                continue
            if change.get('img'):
                self.markets[mid] = {'definition': {}, 'backs': {}}
            market = self.markets.setdefault(mid, {'definition': {}, 'backs': {}})
            if 'marketDefinition' in change:
                market['definition'].update(change['marketDefinition'])
            for runner in change.get('rc', []):
                for level, price, size in runner.get('batb', []):
                    if level == 0:
                        if size == 0:
                            market['backs'].pop(runner['id'], None)
                        elif (type(price) in (int, float) and type(size) in (int, float)
                              and math.isfinite(price) and math.isfinite(size) and 1 < price <= 1000 and size > 0):
                            market['backs'][runner['id']] = price
                        else:
                            raise ValueError('Invalid ladder')
        if not self.ready:
            return None
        quotes = []
        for mid, market in self.markets.items():
            meta, definition = self.metadata[mid], market['definition']
            if (definition.get('status') != 'OPEN' or definition.get('inPlay') is not False
                    or definition.get('marketType') != 'MATCH_ODDS' or str(definition.get('eventTypeId')) != '1'
                    or definition.get('bettingType') != 'ODDS'):
                continue
            kickoff = timestamp(definition.get('marketTime', meta['kickoff'].isoformat()))
            if kickoff <= now:
                continue
            active = {r['id'] for r in definition.get('runners', []) if r.get('status') == 'ACTIVE'}
            if active != set(meta['selections']) or not active <= market['backs'].keys():
                continue
            for sid, selection in meta['selections'].items():
                quotes.append(ReddiceQuote(id=f'betfair:{mid}:{sid}', event_id=f'betfair:{mid}',
                    home_team=meta['home'], away_team=meta['away'], league=meta['league'], kickoff=kickoff,
                    market='1X2', selection=selection, decimal_odds=market['backs'][sid],
                    observed_at=published, source_url=URL))
        return quotes


async def stream_once(publish):
    """Renew discovery every five minutes; every connection starts with a new image."""
    key, token = credentials()
    if not key or not token:
        raise BetfairError('Sett BETFAIR_APP_KEY og BETFAIR_SESSION_TOKEN lokalt i backend/.env.')
    metadata = await catalogue(key, token)
    if not metadata:
        publish([])
        await asyncio.sleep(60)
        return
    context = ssl.create_default_context(cafile=certifi.where())
    reader, writer = await asyncio.wait_for(asyncio.open_connection(
        'stream-api.betfair.com', 443, ssl=context, limit=16 * 1024 * 1024), 15)
    async def send(message):
        writer.write((json.dumps(message) + '\r\n').encode())
        await writer.drain()
    async def receive():
        line = await asyncio.wait_for(reader.readline(), 20)
        if not line:
            raise ConnectionError('Stream disconnected')
        message = json.loads(line)
        if message.get('op') == 'status' and message.get('statusCode') != 'SUCCESS':
            code = message.get('errorCode')
            if code in {'INVALID_APP_KEY', 'INVALID_SESSION_INFORMATION', 'NOT_AUTHORIZED'}:
                raise BetfairError('Betfair avviste appnøkkel/sesjon. Oppdater lokal tilgang og start overvåkingen på nytt.')
            raise BetfairError('Betfair avviste strømabonnementet. Kontroller API-tilgang og abonnementsgrenser.')
        return message
    try:
        await send({'op': 'authentication', 'id': 1, 'appKey': key, 'session': token})
        async with asyncio.timeout(30):
            while True:
                message = await receive()
                if message.get('op') == 'status' and message.get('id') == 1:
                    break
        await send({'op': 'marketSubscription', 'id': 2, 'segmentationEnabled': False,
                    'marketFilter': {'marketIds': list(metadata)},
                    'marketDataFilter': {'fields': ['EX_BEST_OFFERS', 'EX_MARKET_DEF'], 'ladderLevels': 1},
                    'heartbeatMs': 5000, 'conflateMs': 1000})
        cache = MarketCache(metadata)
        loop = asyncio.get_running_loop()
        deadline, image_deadline = loop.time() + 300, loop.time() + 30
        while loop.time() < deadline:
            message = await receive()
            if not cache.ready and loop.time() > image_deadline:
                raise TimeoutError('No initial image')
            if message.get('op') == 'mcm' and message.get('id') == 2:
                quotes = cache.apply(message)
                if quotes is not None:
                    publish(quotes)
    finally:
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), 5)
        except (OSError, asyncio.TimeoutError):
            pass
