"""Betfair Exchange football catalogue."""
from datetime import datetime, timedelta, timezone

import httpx

URL = 'https://www.betfair.com/exchange/plus/football'
CATALOGUE_URL = 'https://api.betfair.com/exchange/betting/rest/v1.0/listMarketCatalogue/'


class BetfairError(RuntimeError):
    """Sanitized user-facing configuration/protocol error."""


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
