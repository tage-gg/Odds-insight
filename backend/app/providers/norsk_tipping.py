"""Read Norsk Tipping's public daily-coupon JSON; no login or bet placement."""
import asyncio
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from .reddice import ReddiceQuote

URL = 'https://www.norsk-tipping.no/sport/oddsen'
API_URL = URL + '/sportsbook/services/content/get'
OSLO = ZoneInfo('Europe/Oslo')
PAGE_SIZE = 35
MAX_PAGES = 100
DAYS_AHEAD = 14
MAX_CONCURRENT_DAYS = 3


class NorskTippingQuote(ReddiceQuote):
    source_url: str = URL


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d+\.\d+', value):
        raise ValueError('Invalid provider ID')
    return value


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Missing timezone')
    return parsed


def page_rows(payload):
    if not isinstance(payload, dict) or payload.get('errorType') or not isinstance(payload.get('data'), list):
        raise ValueError('Unknown Norsk Tipping response')
    if any(not isinstance(row, dict) for row in payload['data']):
        raise ValueError('Invalid event list')
    return payload['data']


def normalize_api(payload, now=None):
    now = now or datetime.now(timezone.utc)
    quotes, skipped, seen = [], 0, set()
    for event in page_rows(payload):
        if event.get('idfoevent') == '_TOKEN_':
            continue
        try:
            event_id = identifier(event['idfoevent'])
            if event_id in seen:
                raise ValueError('Duplicate event')
            seen.add(event_id)
            if event['idfosporttype'] != 'FBL' or event['idfoeventtype'] != 'MATCH' or event['istradable'] is not True:
                raise ValueError('Not open football match')
            kickoff = timestamp(event['tsstart'])
            if not now < kickoff <= now + timedelta(days=180):
                raise ValueError('Not upcoming')
            home, away, league = event['participantname_home'], event['participantname_away'], event['tournamentname']
            if not all(isinstance(v, str) and v.strip() for v in (home, away, league)) or home == away:
                raise ValueError('Invalid fixture')
            markets = [m for m in event['markets'] if m.get('idefmarkettype') == '1' and m.get('name') == 'HUB'
                       and m.get('idfomarkettypecategory') == '1' and m.get('isheadmarket') is True]
            if len(markets) != 1:
                raise ValueError('Missing or ambiguous full-time market')
            market = markets[0]
            market_id = identifier(market['idfomarket'])
            if (market['idfoevent'] != event_id or market['idfosporttype'] != 'FBL'
                    or market['istradable'] is not True or market['is4inrunning'] is not False
                    or market['ismainoutright'] is not False or market['idfobolifestate'] != 'O'
                    or market['isunderover'] is not False or market['ismatchhandicaptype'] is not False
                    or market['idfomarketlinetype'] != 'MONEY' or market['ismainline'] is not True
                    or timestamp(market['tsstart']) != kickoff
                    or market['participantname_home'] != home or market['participantname_away'] != away
                    or not timestamp(market['tsbetstart']) <= now < timestamp(market['tsbetend'])):
                raise ValueError('Closed, live or mismatched market')
            selections = market['selections']
            if len(selections) != 3 or {s['hadvalue'] for s in selections} != {'H', 'D', 'A'}:
                raise ValueError('Incomplete market')
            batch, selection_ids = [], set()
            for selection in selections:
                selection_id = identifier(selection['idfoselection'])
                if (selection_id in selection_ids or selection['idfomarket'] != market_id
                        or selection['idfobolifestate'] != 'N' or selection['idfoselectionsuspensiontype'] != ''):
                    raise ValueError('Suspended or invalid selection')
                selection_ids.add(selection_id)
                outcome = selection['hadvalue']
                if selection['name'] != {'H': home, 'D': 'Uavgjort', 'A': away}[outcome]:
                    raise ValueError('Mismatched outcome')
                numerator, denominator = selection['currentpriceup'], selection['currentpricedown']
                if not all(isinstance(v, str) and re.fullmatch(r'[0-9]+', v) for v in (numerator, denominator)):
                    raise ValueError('Invalid fractional price')
                if int(numerator) <= 0 or int(denominator) <= 0:
                    raise ValueError('Invalid price')
                batch.append(NorskTippingQuote(
                    id=f'nt:{event_id}:{market_id}:{selection_id}', event_id=f'nt:{event_id}',
                    league=league, home_team=home, away_team=away, kickoff=kickoff, market='1X2',
                    selection={'H': home, 'D': 'Uavgjort', 'A': away}[outcome],
                    decimal_odds=1 + int(numerator) / int(denominator), observed_at=now))
            quotes.extend(batch)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            skipped += 1
    return quotes, skipped


async def fetch_quotes(*, kickoff=None):
    now = datetime.now(timezone.utc)
    day = now.astimezone(OSLO).date()
    quotes, skipped, seen_events = [], 0, set()
    try:
        async with asyncio.timeout(120):
            async with httpx.AsyncClient(timeout=20, headers={'poseidon': 'oddsen', 'Accept': 'application/json'}) as client:
                semaphore = asyncio.Semaphore(MAX_CONCURRENT_DAYS)

                async def fetch_day(offset):
                    async with semaphore:
                        date_key = (day + timedelta(days=offset)).strftime('%Y%m%d')
                        events = []
                        ids_seen = set()
                        for page in range(MAX_PAGES):
                            response = await client.post(API_URL, json={
                                'contentId': {'type': 'eventListBySportTypeDay', 'id': f'FBL/{date_key}/{page}/{PAGE_SIZE}/D'},
                                'clientContext': {'language': 'NO', 'ipAddress': '0.0.0.0'}})
                            response.raise_for_status()
                            payload = response.json()
                            # Observed response for a day without a published coupon.
                            # A missing later page is still an incomplete snapshot.
                            if (page == 0 and isinstance(payload, dict)
                                    and payload.get('errorType') == 'CONTENT_NOT_FOUND'
                                    and payload.get('data') == ['eventListBySportTypeDay',
                                        f'FBL/{date_key}/0/{PAGE_SIZE}/D', 'ContentServiceImpl.get()']):
                                return []
                            rows = page_rows(payload)
                            actual = [r for r in rows if r.get('idfoevent') != '_TOKEN_']
                            ids = [identifier(r.get('idfoevent')) for r in actual]
                            if len(set(ids)) != len(ids) or ids_seen.intersection(ids):
                                raise ValueError('Repeated events across pages')
                            ids_seen.update(ids)
                            events.extend(actual)
                            if len(actual) == len(rows):
                                return events
                        raise ValueError('Pagination limit reached; incomplete snapshot')

                offsets = range(DAYS_AHEAD) if kickoff is None else [(kickoff.astimezone(OSLO).date()-day).days]
                tasks = [asyncio.create_task(fetch_day(offset)) for offset in offsets]
                try:
                    days = await asyncio.gather(*tasks)
                finally:
                    for task in tasks:
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                for rows in days:
                    ids = {r['idfoevent'] for r in rows}
                    if seen_events.intersection(ids):
                        raise ValueError('Repeated events across days')
                    seen_events.update(ids)
                    parsed, count = normalize_api({'data': rows})
                    quotes.extend(parsed)
                    skipped += count
    except httpx.HTTPStatusError as error:
        raise RuntimeError(f'Norsk Tipping API svarte HTTP {error.response.status_code}. Tidligere odds er beholdt.') from None
    except (httpx.RequestError, TimeoutError, ValueError, TypeError):
        raise RuntimeError('Norsk Tipping API kunne ikke levere et komplett, gyldig uttrekk. Tidligere odds er beholdt.') from None
    if not quotes:
        raise RuntimeError('Ingen gyldige kommende HUB-priser fra Norsk Tipping. Tidligere odds er beholdt.')
    return quotes, skipped
