"""Public Betway sports-page snapshots (observed Next.js EMOS data).

Discovers leagues in All, then reads a bounded selection of full-time 1X2 markets.
No JavaScript evaluation, account session, or guessed API endpoints are used.
"""
import asyncio
import json
import re
import time
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from math import isfinite

from .reddice import ReddiceQuote

URL = 'https://betway.com/g/en/sports'
ALL_URL = URL + '/cat/soccer/all'
GROUP_PREFIX = URL + '/grp/soccer/'
# Keep the fan-out bounded while overlapping network waits across leagues.
MAX_PARALLEL_REQUESTS = 4
ROUND_LIMIT = 12
CORE = ('england/premier-league', 'spain/la-liga', 'germany/bundesliga',
        'italy/serie-a', 'france/ligue-1', 'norway/eliteserien',
        'uefa-club-competitions/champions-league', 'uefa-club-competitions/uefa-europa-league')
_league_by_quote = {}


def round_urls(leagues, minute):
    if len(leagues) <= ROUND_LIMIT:
        return leagues
    fixed = [GROUP_PREFIX + key for key in CORE if GROUP_PREFIX + key in leagues]
    other = [url for url in leagues if url not in fixed]
    slots = ROUND_LIMIT - len(fixed)
    return fixed + [other[(minute * slots + n) % len(other)] for n in range(slots)]


class UnavailableLeague(RuntimeError):
    """A missing or stale league must not replace fresh prices from other leagues."""


def response_time(headers, now):
    try:
        date = re.search(rb'^ODDS_DATE:([^\r\n]+)', headers, re.M)[1].decode('ascii')
        age = re.search(rb'^ODDS_AGE:([^\r\n]*)', headers, re.M)[1]
        if age and not age.isdigit():
            raise ValueError()
        stamp = min(now - timedelta(seconds=int(age or 0)), parsedate_to_datetime(date))
        if now - stamp >= timedelta(seconds=60):
            raise ValueError()
        return stamp
    except (TypeError, ValueError, OverflowError, IndexError):
        raise UnavailableLeague('Betway mangler en fersk serverdato.') from None


class BetwayQuote(ReddiceQuote):
    source_url: str = URL


def extract_snapshot(html):
    chunks = re.findall(r'self\.__next_f\.push\((\[1,.*?\])\)</script>', html, re.DOTALL)
    stream = ''.join(json.loads(chunk)[1] for chunk in chunks)
    tables = {key: {} for key in ('events', 'markets', 'outcomes')}
    found = False

    def walk(value):
        nonlocal found
        if isinstance(value, dict):
            emos = value.get('emos')
            if isinstance(emos, dict):
                found = True
                for key in tables:
                    if not isinstance(emos.get(key), dict):
                        raise ValueError('Unknown Betway table')
                    for identity, row in emos[key].items():
                        old = tables[key].get(identity)
                        if old is not None and old != row:
                            raise ValueError('Conflicting Betway snapshots')
                        tables[key][identity] = row
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    for line in stream.splitlines():
        try:
            value = json.loads(line.split(':', 1)[1])
        except (ValueError, IndexError):
            continue  # Flight module references and text records are not JSON data.
        walk(value)
    if not found:
        raise ValueError('Missing Betway snapshot')
    return tables


def identifier(value):
    if type(value) is not int or value <= 0:
        raise ValueError('Invalid Betway ID')
    return value


def normalize_api(payload, now=None):
    if isinstance(payload, dict) and 'scoreboards' in payload:
        return normalize_league(payload, now)
    now = now or datetime.now(timezone.utc)
    if not isinstance(payload, dict) or any(not isinstance(payload.get(k), dict) for k in ('events', 'markets', 'outcomes')):
        raise ValueError('Unknown Betway snapshot')
    quotes, skipped = [], 0
    for key, event in payload['events'].items():
        try:
            eid = identifier(event['Id'])
            if str(eid) != key or event['CategoryCName'] != 'soccer':
                raise ValueError('Not football')
            if any(event[k] is not False for k in ('IsLive', 'IsOutright', 'IsVirtual', 'IsSuspended')):
                raise ValueError('Not open prematch football')
            if type(event['Milliseconds']) is not int:
                raise ValueError('Invalid kickoff')
            kickoff = datetime.fromtimestamp(event['Milliseconds'] / 1000, timezone.utc)
            if not now < kickoff <= now + timedelta(days=180):
                raise ValueError('Not upcoming')
            home, away, league = (event[k] for k in ('HomeTeamName', 'AwayTeamName', 'GroupName'))
            if not all(isinstance(v, str) and v.strip() for v in (home, away, league)) or home.casefold() == away.casefold():
                raise ValueError('Invalid teams or league')
            mid = identifier(event['FilterMarkets']['win-draw-win'])
            market = payload['markets'][str(mid)]
            if (mid not in event['Markets'] or market['Id'] != mid or market['EventId'] != eid
                    or market['TypeCName'] != 'win-draw-win' or market['MarketCName'] != 'win-draw-win'
                    or market['Title'] != 'Win/Draw/Win' or market['Handicap'] != 0
                    or market['IsSuspended'] is not False):
                raise ValueError('Not full-time match result')
            groups = market['OutcomeGroups']
            if set(groups) != {'home', 'draw', 'away'} or any(len(groups[k]['outcomes']) != 1 for k in groups):
                raise ValueError('Incomplete 1X2')
            ids = [identifier(groups[k]['outcomes'][0]) for k in ('home', 'draw', 'away')]
            if len(set(ids)) != 3 or market['Outcomes'] != [ids]:
                raise ValueError('Ambiguous outcomes')
            batch = []
            for oid, name, label in zip(ids, (home, 'Draw', away), (home, 'Uavgjort', away)):
                outcome = payload['outcomes'][str(oid)]
                if (outcome['Id'] != oid or outcome['EventId'] != eid or outcome['MarketId'] != mid
                        or outcome['BetName'] != name or outcome['IsDisplay'] is not True or outcome['IsActive'] is not True):
                    raise ValueError('Inactive or mismatched outcome')
                price = outcome['OddsDecimal']
                if type(price) not in (float, int) or not isfinite(price) or not 1 < price <= 1000:
                    raise ValueError('Invalid price')
                batch.append(BetwayQuote(id=f'betway:{eid}:{mid}:{oid}', event_id=f'betway:{eid}',
                    league=league, home_team=home, away_team=away, kickoff=kickoff,
                    market='1X2', selection=label, decimal_odds=price, observed_at=now))
            quotes.extend(batch)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            skipped += 1
    return quotes, skipped


def extract_league(html, field="matchEmos"):
    """Read only match tables; ignore promotions and outright tables."""
    chunks = re.findall(r'self\.__next_f\.push\((\[1,.*?\])\)</script>', html, re.DOTALL)
    stream = ''.join(json.loads(chunk)[1] for chunk in chunks)
    tables = {key: {} for key in ('events', 'markets', 'outcomes', 'scoreboards')}
    found = False

    def walk(value):
        nonlocal found
        if isinstance(value, dict):
            if field in value:
                blocks = value[field]
                if not isinstance(blocks, list):
                    raise ValueError('Unknown Betway league data')
                found = True
                for block in blocks:
                    if not isinstance(block, dict):
                        raise ValueError('Unresolved Betway league block')
                    for key in tables:
                        if not isinstance(block.get(key), dict):
                            raise ValueError('Missing Betway league match datale')
                        for identity, row in block[key].items():
                            old = tables[key].get(identity)
                            if old is not None and old != row:
                                raise ValueError('Conflicting Betway league snapshots')
                            tables[key][identity] = row
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    for line in stream.splitlines():
        try:
            value = json.loads(line.split(':', 1)[1])
        except (ValueError, IndexError):
            continue
        walk(value)
    if not found:
        raise ValueError('Missing Betway league match data')
    return tables


def normalize_league(payload, now=None):
    now = now or datetime.now(timezone.utc)
    if any(not isinstance(payload.get(k), dict) for k in ('events', 'markets', 'outcomes', 'scoreboards')):
        raise ValueError('Unknown Betway league tables')
    by_event = {}
    for key, market in payload['markets'].items():
        if not isinstance(market, dict):
            raise ValueError('Unknown Betway market')
        if market.get('marketCName') == 'win-draw-win':
            if str(identifier(market['id'])) != key:
                raise ValueError('Mismatched market ID')
            by_event.setdefault(identifier(market['eventId']), []).append(market)
    quotes, skipped = [], 0
    for key, event in payload['events'].items():
        try:
            eid = identifier(event['id'])
            if (str(eid) != key or event['categoryCName'] != 'soccer'
                    or any(event[k] is not False for k in ('started', 'outright', 'suspended'))):
                raise ValueError('Not open prematch football')
            kickoff = datetime.fromisoformat(event['startsAt'].replace('Z', '+00:00'))
            if kickoff.tzinfo is None or not now < kickoff <= now + timedelta(days=180):
                raise ValueError('Not upcoming')
            board = payload['scoreboards'][key]
            if (board['eventId'] != eid or board['started'] is not False
                    or board['categoryCName'] != 'soccer' or board['startsAt'] != event['startsAt']):
                raise ValueError('Mismatched scoreboard')
            home, away, league = board['homeParticipantName'], board['awayParticipantName'], event['groupName']
            if not all(isinstance(v, str) and v.strip() for v in (home, away, league)) or home.casefold() == away.casefold():
                raise ValueError('Invalid teams')
            markets = by_event.get(eid, [])
            if len(markets) != 1:
                raise ValueError('Missing or ambiguous full-time 1X2')
            market = markets[0]
            mid = market['id']
            if (market['typeCName'] != 'win-draw-win' or market['name']['default'] != 'Win/Draw/Win'
                    or market['suspended'] is not False or market['handicap'] != 0):
                raise ValueError('Not standard full-time market')
            ids = [identifier(i) for i in market['outcomes']]
            if len(ids) != 3 or len(set(ids)) != 3:
                raise ValueError('Incomplete 1X2')
            batch, labels = [], set()
            for oid in ids:
                outcome = payload['outcomes'][str(oid)]
                side = outcome['name']['coupon']
                if side not in ('Home', 'Draw', 'Away') or side in labels:
                    raise ValueError('Ambiguous selection')
                labels.add(side)
                name = {'Home': home, 'Draw': 'Draw', 'Away': away}[side]
                if (outcome['id'] != oid or outcome['eventId'] != eid or outcome['marketId'] != mid
                        or outcome['name']['default'] != name or outcome['displayed'] is not True
                        or outcome['suspended'] is not False):
                    raise ValueError('Inactive or mismatched outcome')
                if side != 'Draw' and outcome['participantId'] != board[side.lower() + 'ParticipantId']:
                    raise ValueError('Mismatched participant')
                price = outcome['oddsDecimal']
                if type(price) not in (int, float) or not isfinite(price) or not 1 < price <= 1000:
                    raise ValueError('Invalid odds')
                batch.append(BetwayQuote(id=f'betway:{eid}:{mid}:{oid}', event_id=f'betway:{eid}',
                    league=league, home_team=home, away_team=away, kickoff=kickoff, market='1X2',
                    selection='Uavgjort' if side == 'Draw' else name, decimal_odds=price, observed_at=now))
            quotes.extend(batch)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            skipped += 1
    return quotes, skipped


def extract_leagues(html):
    chunks = re.findall(r'self\.__next_f\.push\((\[1,.*?\])\)</script>', html, re.DOTALL)
    stream = ''.join(json.loads(chunk)[1] for chunk in chunks)
    urls = set()
    found = False

    def walk(value):
        nonlocal found
        if isinstance(value, dict):
            if 'allTabData' in value:
                found = True
                sections = value['allTabData']['sections']
                if not isinstance(sections, list):
                    raise ValueError('Unknown All sections')
                for section in sections:
                    for league in section['items']:
                        parts = (section['id'], league['id'])
                        if any(not isinstance(p, str) or not re.fullmatch(r'[a-z0-9-]+', p) for p in parts):
                            raise ValueError('Invalid league path')
                        urls.add(GROUP_PREFIX + '/'.join(parts))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    for line in stream.splitlines():
        try:
            value = json.loads(line.split(':', 1)[1])
        except (ValueError, IndexError):
            continue
        walk(value)
    if not found or not urls or len(urls) > 500:
        raise ValueError('Missing or excessive Betway league list')
    return sorted(urls)


async def request_payload(url=ALL_URL):
    # Fixed public URL, no shell or account credentials.
    try:
        process = await asyncio.create_subprocess_exec(
            'curl', '--disable', '--proto', '=https', '--silent', '--show-error', '--fail', '--compressed', '--max-time', '30',
            '--write-out', '%{stderr}\nODDS_HTTP_STATUS:%{http_code}\nODDS_DATE:%header{date}\nODDS_AGE:%header{age}\n',
            '-L', '-H', 'Accept-Language: en-GB', '-H', 'Cache-Control: no-cache', url,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except OSError as error:
        raise RuntimeError('Betway-henting krever curl installert på backend-maskinen.') from error
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=35)
    except (asyncio.TimeoutError, asyncio.CancelledError) as error:
        if process.returncode is None:
            process.kill()
        await process.communicate()
        if isinstance(error, asyncio.CancelledError):
            raise
        raise RuntimeError('Betway-siden brukte for lang tid. Tidligere odds er beholdt.') from error
    if process.returncode:
        status = re.search(rb'ODDS_HTTP_STATUS:(\d{3})', stderr)
        code = status[1].decode() if status else None
        page = 'All-siden' if url == ALL_URL else 'en ligaside'
        if code == '404':
            reason = f'Betway returnerte HTTP 404 for {page} (siden finnes ikke).'
        elif code in ('401', '403', '451'):
            reason = f'Betway avviste tilgang til {page} (HTTP {code}).'
        elif code == '429':
            reason = 'Betway begrenser antall forespørsler (HTTP 429). Prøv igjen senere.'
        elif code and code != '000':
            reason = f'Betway kunne ikke levere {page} (HTTP {code}).'
        elif process.returncode == 28:
            reason = 'Betway-siden brukte for lang tid.'
        else:
            reason = f'Betway-siden kunne ikke hentes (curl-feilkode {process.returncode}).'
        if code == '404' and url != ALL_URL:
            raise UnavailableLeague(reason)
        raise RuntimeError(reason + ' Tidligere odds er beholdt.')
    try:
        html = stdout.decode('utf-8')
        if url == ALL_URL:
            return extract_leagues(html)
        payload = extract_league(html)
        payload['observed_at'] = response_time(stderr, datetime.now(timezone.utc))
        return payload
    except (ValueError, TypeError, KeyError, UnicodeError) as error:
        raise RuntimeError('Ukjent datastruktur fra Betway-siden. Tidligere odds er beholdt.') from error


async def fetch_quotes(*, quote_id=None):
    if quote_id is not None:
        if quote_id not in _league_by_quote:
            raise RuntimeError('Betway mangler liga for denne prisen.')
        leagues = [_league_by_quote[quote_id]]
    else:
        leagues = round_urls(await request_payload(), int(time.time() // 60))
    semaphore = asyncio.Semaphore(MAX_PARALLEL_REQUESTS)

    async def fetch_league(url):
        async with semaphore:
            try:
                payload = await request_payload(url)
                if 'observed_at' in payload:
                    return normalize_league(payload, payload['observed_at'])
                return normalize_league(payload)
            except UnavailableLeague:
                if quote_id is not None:
                    raise
                return [], 1
            except (ValueError, KeyError, TypeError) as error:
                raise RuntimeError('Ukjent ligaformat fra Betway. Tidligere odds er beholdt.') from error

    tasks = [asyncio.create_task(fetch_league(url)) for url in leagues]
    try:
        results = await asyncio.wait_for(asyncio.gather(*tasks), timeout=240)
    except BaseException as error:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if isinstance(error, asyncio.TimeoutError):
            raise RuntimeError('Betway All-hentingen tok for lang tid. Tidligere odds er beholdt.') from error
        raise
    # Some competitions may repeat an event. Keep a whole, most recently observed
    # market so prices from separate snapshots are never mixed.
    markets = {}
    skipped = 0
    routes = {}
    for url, (quotes, ignored) in zip(leagues, results):
        skipped += ignored
        for start in range(0, len(quotes), 3):
            batch = quotes[start:start + 3]
            old = markets.get(batch[0].event_id)
            if old is None or batch[0].observed_at > old[0].observed_at:
                markets[batch[0].event_id] = batch
                routes[batch[0].event_id] = url
    quotes = [q for batch in markets.values() for q in batch]
    if not quotes:
        raise RuntimeError('Ingen gyldige kommende fotballodds fra Betway All. Tidligere odds er beholdt.')
    if quote_id is None:
        _league_by_quote.clear()
        _league_by_quote.update((q.id, routes[q.event_id]) for q in quotes)
    return quotes, skipped
