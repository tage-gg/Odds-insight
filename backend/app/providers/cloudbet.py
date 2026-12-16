"""Read-only Cloudbet Feed and Account APIs."""
import asyncio
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx

from .reddice import ReddiceQuote

BASE = 'https://sports-api.cloudbet.com/pub/'
MARKET = 'soccer.match_odds'


class CloudbetError(RuntimeError):
    """Only fixed messages safe for display."""


class NoOdds(CloudbetError):
    """The feed responded but did not offer a complete market."""


def api_key():
    return os.getenv('CLOUDBET_API_KEY', '').strip()


def client():
    key = api_key()
    if not re.fullmatch(r'[A-Za-z0-9._=-]+', key):
        raise CloudbetError('Cloudbet trenger selve RAW-nøkkelen i CLOUDBET_API_KEY.')
    return httpx.AsyncClient(base_url=BASE, timeout=15, headers={
        'X-API-Key': key, 'Accept': 'application/json', 'Content-Type': 'application/json'})


async def get(api, path, **params):
    try:
        response = await api.get(path, params=params)
        if response.status_code in (401, 403):
            raise CloudbetError('Cloudbet avviste tilgangen. Sjekk nøkkelen og API-rettighetene.')
        if response.status_code == 429:
            raise CloudbetError('Cloudbet har begrenset antall forespørsler. Prøv igjen senere.')
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise CloudbetError('Cloudbet svarte ikke med gyldige data. Prøv igjen senere.') from None


def parse_event(event, stamp, league=''):
    if event['status'] != 'TRADING' or (event.get('sport') or {}).get('key') not in (None, 'soccer'):
        return []
    eid = str(event['id'])
    # The bulk feed may omit startTime. The shortlist requires an exact
    # match with other sources before a cutoff can be used for comparison.
    kickoff = datetime.fromisoformat(event.get('startTime') or event['cutoffTime'])
    if not re.fullmatch('[1-9][0-9]*', eid) or kickoff <= stamp:
        return []
    if event.get('cutoffTime') and datetime.fromisoformat(event['cutoffTime']) <= stamp:
        return []
    home, away = event['home']['name'].strip(), event['away']['name'].strip()
    names = {'home': home, 'draw': 'Uavgjort', 'away': away}
    if not home or not away or len(set(names.values())) != 3:
        return []
    markets = event['markets']
    market = markets.get(MARKET) or markets['soccer.matchOdds']
    prices = {}
    for row in market['submarkets']['period=ft']['selections']:
        if row['status'] != 'SELECTION_ENABLED' or row.get('side', 'BACK') != 'BACK':
            continue
        outcome = row['outcome']
        if outcome not in names or outcome in prices:
            return []
        prices[outcome] = row['price']
    if prices.keys() != names.keys():
        return []
    return [ReddiceQuote(id=f'cloudbet:{eid}:{side}', event_id=f'cloudbet:{eid}',
            league=(event.get('competition') or {}).get('name') or league or 'Fotball',
            home_team=home, away_team=away, kickoff=kickoff, market='1X2',
            selection=name, decimal_odds=prices[side], observed_at=stamp,
            source_url='https://www.cloudbet.com/en/sports/soccer')
            for side, name in names.items()]


def events(data):
    if isinstance(data, list):
        data = {'events': data}
    if not isinstance(data, dict) or not ('events' in data or 'competitions' in data):
        raise CloudbetError('Cloudbet sendte et ukjent kampformat.')
    for group in data.get('competitions', [data]):
        for event in group.get('events', []):
            yield event, group.get('name')


def normalize(data, stamp):
    quotes, skipped = [], 0
    for event, league in events(data):
        try:
            rows = parse_event(event, stamp, league)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            rows = []
        quotes.extend(rows)
        skipped += not rows
    return quotes, skipped


def match_markets(data):
    for event, _ in events(data):
        markets = event.get('markets') or {}
        market = markets.get(MARKET) or markets.get('soccer.matchOdds')
        if market:
            yield market


def missing_prices(data, count):
    markets = list(match_markets(data))
    if not markets:
        return NoOdds(f'Cloudbet sendte {count} kamper uten 1X2-marked. Sjekk om API-tilgangen dekker fotball før kampstart.')
    periods = [m['submarkets']['period=ft'] for m in markets if 'period=ft' in m.get('submarkets', {})]
    if not periods:
        return CloudbetError(f'Fant {len(markets)} 1X2-markeder, men ingen med forventet periode for ordinær tid (period=ft).')
    rows = [r for period in periods for r in period.get('selections', []) if r.get('side', 'BACK') == 'BACK']
    if rows and all(r.get('status') == 'SELECTION_DISABLED' for r in rows):
        return NoOdds(f'Cloudbet har deaktivert alle {len(rows)} 1X2-utfall i API-svaret. Kontakt Cloudbet om tilgang til fotballodds før kampstart.')
    enabled = sum(r.get('status') == 'SELECTION_ENABLED' for r in rows)
    if enabled and all(r.get('status') != 'SELECTION_ENABLED' or r.get('price') in (0, '0', None) for r in rows):
        return NoOdds('Cloudbet returnerte bare null eller manglende pris på åpne 1X2-utfall.')
    return CloudbetError(f'Cloudbet sendte {count} kamper, {len(periods)} fulltidsspill og {enabled} åpne utfall av {len(rows)}. Ingen komplette 1X2-priser kunne bekreftes før avspark.')


async def fetch_quotes(*, quote_id=None):
    stamp = datetime.now(timezone.utc)
    async with client() as api:
        if quote_id is not None:
            match = re.fullmatch(r'cloudbet:([1-9][0-9]*):(home|draw|away)', quote_id)
            if not match:
                raise ValueError('Invalid Cloudbet quote')
            data = await get(api, 'v2/odds/events/' + match[1])
            return normalize({'events': [data.get('event', data)]}, stamp)
        params = {'sport': 'soccer', 'limit': 1000, 'from': int(stamp.timestamp()),
                  'to': int((stamp + timedelta(days=3)).timestamp())}
        data = await get(api, 'v2/odds/events', markets=MARKET, **params)
        # The Feed API examples also use camelCase for the market filter.
        if not any(match_markets(data)):
            alternate = await get(api, 'v2/odds/events', markets='soccer.matchOdds', **params)
            if any(match_markets(alternate)) or not any(events(data)):
                data = alternate
    quotes, skipped = normalize(data, stamp)
    if not quotes:
        if not skipped:
            raise NoOdds('Cloudbet returnerte ingen kamper for de neste tre døgnene.')
        raise missing_prices(data, skipped)
    return quotes, skipped


async def balances():
    async with asyncio.timeout(30), client() as api:
        codes = (await get(api, 'v1/account/currencies'))['currencies']
        currencies = sorted({c for c in codes if re.fullmatch('[A-Z0-9]{2,12}', c)})
        if not currencies:
            raise CloudbetError('Cloudbet returnerte ingen ordinære kontovalutaer.')
        limit = asyncio.Semaphore(3)

        async def read(code):
            async with limit:
                data = await get(api, f'v1/account/currencies/{code}/balance')
                amount = Decimal(str(data['amount']))
                if not amount.is_finite() or amount < 0:
                    raise ValueError()
                return amount, code

        results = await asyncio.gather(*(read(c) for c in currencies), return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                raise result
        return [(amount, code) for amount, code in results if amount > 0]
