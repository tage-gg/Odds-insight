"""Pinnacle's public website guest feed; reference-only, prematch full-time 1X2."""
import asyncio
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from math import isfinite

import httpx
from .reddice import ReddiceQuote

URL = 'https://www.pinnacle.com/en/soccer'
# Guest responses advertise roughly 15-minute caching. Match the existing
# 30-minute comparison-feed limit and preserve the upstream age.
REFERENCE_MAX_AGE = timedelta(minutes=30)
CONFIG_URL = 'https://www.pinnacle.com/config/app.json'
API_ROOT = 'https://guest.api.arcadia.pinnacle.com/0.1'
MATCHUPS_URL = API_ROOT + '/sports/29/matchups?withSpecials=false'
MARKETS_URL = API_ROOT + '/sports/29/markets/straight?primaryOnly=true&withSpecials=false'


class PinnacleQuote(ReddiceQuote):
    source_url: str = URL


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Missing timezone')
    return result


def identifier(value):
    if type(value) is not int or value <= 0:
        raise ValueError('Invalid ID')
    return value


def decimal_price(value):
    # Arcadia prices use American odds; never infer decimal format by magnitude.
    if type(value) not in (int, float) or not isfinite(value) or abs(value) < 100:
        raise ValueError('Invalid American odds')
    return 1 + (value / 100 if value > 0 else 100 / -value)


def normalize_api(matchups, markets, now=None, observed_at=None):
    now = now or datetime.now(timezone.utc)
    observed_at = observed_at or now
    if not now - REFERENCE_MAX_AGE < observed_at <= now:
        raise ValueError('Stale snapshot')
    if any(not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows)
           for rows in (matchups, markets)):
        raise ValueError('Unknown Pinnacle response')
    grouped = defaultdict(list)
    for market in markets:
        if market.get('type') == 'moneyline' and market.get('period') == 0:
            grouped[identifier(market['matchupId'])].append(market)
    quotes, skipped, seen = [], 0, set()
    for event in matchups:
        try:
            eid = identifier(event['id'])
            if eid in seen:
                raise RuntimeError('Duplicate Pinnacle match')
            seen.add(eid)
            if (event['league']['sport']['id'] != 29 or event['type'] != 'matchup'
                    or event['units'] != 'Regular' or event['isLive'] is not False
                    or event['status'] != 'pending' or event['parentId'] is not None
                    or event['hasMarkets'] is not True):
                raise ValueError('Not regular prematch soccer')
            kickoff = timestamp(event['startTime'])
            if not now < kickoff <= now + timedelta(days=180):
                raise ValueError('Not upcoming')
            participants = event['participants']
            if len(participants) != 2 or {p['alignment'] for p in participants} != {'home', 'away'}:
                raise ValueError('Ambiguous teams')
            names = {p['alignment']: p['name'] for p in participants}
            home, away, league = names['home'], names['away'], event['league']['name']
            if not all(isinstance(v, str) and v.strip() for v in (home, away, league)) or home == away:
                raise ValueError('Invalid teams or league')
            periods = [p for p in event['periods'] if p['period'] == 0]
            if (len(periods) != 1 or periods[0]['status'] != 'open'
                    or periods[0]['hasMoneyline'] is not True or timestamp(periods[0]['cutoffAt']) <= now):
                raise ValueError('Closed full-time period')
            candidates = grouped[eid]
            if len(candidates) != 1:
                raise ValueError('Missing or ambiguous moneyline')
            market = candidates[0]
            if (market['key'] != 's;0;m' or market['isAlternate'] is not False
                    or market['status'] != 'open' or timestamp(market['cutoffAt']) <= now):
                raise ValueError('Not open primary full-time market')
            prices = market['prices']
            if len(prices) != 3 or {p['designation'] for p in prices} != {'home', 'draw', 'away'}:
                raise ValueError('Incomplete three-way prices')
            batch = []
            for price in prices:
                side = price['designation']
                batch.append(PinnacleQuote(id=f'pinnacle:{eid}:{side}', event_id=f'pinnacle:{eid}',
                    league=league, home_team=home, away_team=away, kickoff=kickoff,
                    market='1X2', selection='Uavgjort' if side == 'draw' else names[side],
                    decimal_odds=decimal_price(price['price']), observed_at=observed_at))
            quotes.extend(batch)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            skipped += 1
    return quotes, skipped


async def request_payload(client, url, headers=None):
    response = await client.get(url, headers=headers)
    response.raise_for_status()
    received = datetime.now(timezone.utc)
    # Reject old proxy snapshots instead of renewing them at each poll.
    dated = parsedate_to_datetime(response.headers['date']) if 'date' in response.headers else received
    age = float(response.headers.get('age', '0'))
    if not isfinite(age) or age < 0:
        raise ValueError('Invalid cache age')
    observed = min(received, dated, received - timedelta(seconds=age))
    if url != CONFIG_URL and received - observed >= REFERENCE_MAX_AGE:
        raise ValueError('Cached response expired')
    return response.json(), observed


async def fetch_quotes():
    async def collect():
        async with httpx.AsyncClient(timeout=30, headers={
                'Accept': 'application/json', 'Origin': 'https://www.pinnacle.com',
                'Cache-Control': 'no-cache'}) as client:
            config, _ = await request_payload(client, CONFIG_URL)
            key = config['api']['haywire']['apiKey']  # Public website key, not an account credential.
            if not isinstance(key, str) or not key.strip():
                raise ValueError('Missing public client key')
            responses = await asyncio.gather(
                request_payload(client, MATCHUPS_URL, {'X-API-Key': key}),
                request_payload(client, MARKETS_URL, {'X-API-Key': key}), return_exceptions=True)
            for result in responses:
                if isinstance(result, BaseException):
                    raise result
            (matchups, match_time), (markets, market_time) = responses
            quotes, skipped = normalize_api(matchups, markets, observed_at=min(match_time, market_time))
            if not quotes:
                raise ValueError('No valid upcoming prices')
            return quotes, skipped
    try:
        return await asyncio.wait_for(collect(), timeout=65)
    except httpx.HTTPStatusError as error:
        response = error.response
        stage = 'konfigurasjonen' if str(response.request.url) == CONFIG_URL else 'gjestefeeden'
        code = response.status_code
        if response.is_redirect:
            # Only expose the destination hostname, never arbitrary response text
            # or query parameters. A regional HTML site is not the JSON feed.
            try:
                host = httpx.URL(response.headers.get('location', '')).host
            except httpx.InvalidURL:
                host = ''
            destination = f' til {host}' if host else ''
            reason = f'Pinnacle videresendte {stage}{destination} (HTTP {code}). Den forventede JSON-feeden er ikke tilgjengelig fra denne tilkoblingen.'
        else:
            reason = f'Pinnacle kunne ikke levere {stage} (HTTP {code}).'
        raise RuntimeError(reason + ' Tidligere odds er beholdt.') from error
    except (httpx.TimeoutException, asyncio.TimeoutError) as error:
        raise RuntimeError('Pinnacle brukte for lang tid. Tidligere odds er beholdt.') from error
    except httpx.RequestError as error:
        raise RuntimeError('Kunne ikke koble til Pinnacle. Kontroller nettverk og DNS. Tidligere odds er beholdt.') from error
    except (httpx.HTTPError, KeyError, ValueError, TypeError, RuntimeError, asyncio.TimeoutError) as error:
        raise RuntimeError('Pinnacle-gjestefeeden kunne ikke hentes eller manglet gyldige fulltid 1X2-priser. Tidligere odds er beholdt.') from error
