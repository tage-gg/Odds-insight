"""Public Marathonbet prematch JSON. No account credentials or browser required."""
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone

from .reddice import ReddiceQuote
from ..event_links import marathon_event_url

URL = 'https://new.marathonbet.com/en/betting'
API_BASE = 'https://new.marathonbet.com/eag/event-line/api/v1'
API_URL = API_BASE + '/sports/11/containers/prematch'
MAX_CONCURRENT_REQUESTS = 4


class MarathonQuote(ReddiceQuote):
    source_url: str = URL


def normalize_api(payload, now=None):
    now = now or datetime.now(timezone.utc)
    if not isinstance(payload, dict) or not isinstance(payload.get('items'), list):
        raise ValueError('Unknown Marathonbet response')
    quotes, skipped, seen = [], 0, set()
    for sport in payload['items']:
        if not isinstance(sport, dict):
            raise ValueError('Invalid sport')
        if sport.get('sportCode') != 'Football':
            continue
        if not isinstance(sport.get('events'), list):
            raise ValueError('Missing events')
        for event in sport['events']:
            try:
                if event['sportCode'] != 'Football' or event['live'] is not False or event['outrightFlagOnly'] is not False:
                    raise ValueError('Not prematch football')
                event_id = event['eventId']
                if type(event_id) is not int or event_id in seen:
                    raise ValueError('Invalid or duplicate event')
                seen.add(event_id)
                if type(event['displayTime']) is not int:
                    raise ValueError('Unknown kickoff')
                kickoff = datetime.fromtimestamp(event['displayTime'] / 1000, timezone.utc)
                if not now < kickoff <= now + timedelta(days=180):
                    raise ValueError('Not upcoming')
                teams = []
                for side, key in [('HOME', 'homeTeam'), ('AWAY', 'awayTeam')]:
                    members = [m for m in event[key]['members'] if m['role'] == 'Team' and m['competitor'] == side]
                    if len(members) != 1 or not isinstance(members[0]['name'], str) or not members[0]['name'].strip():
                        raise ValueError('Ambiguous team')
                    teams.append(members[0]['name'])
                home, away = teams
                if home == away:
                    raise ValueError('Identical teams')
                league = event['seo']['tournament']['name']
                if not isinstance(league, str) or not league.strip():
                    raise ValueError('Missing league')
                market_id = event['mainMarketId']
                market = event['markets'][str(market_id)]
                if (market['marketId'] != market_id or market['model'] != 'MTCH_R'
                        or market['electedType'] != 'Match_Result' or market['state'] != 'ACTIVE'):
                    raise ValueError('Not active full-time match result')
                groups = [g for g in event['marketGroups'] if g.get('marketId') == market_id]
                if len(groups) != 1:
                    raise ValueError('Ambiguous market')
                cells = [c for row in groups[0]['rows'] for c in row['cells']]
                if len(cells) != 3 or {c['cellLabel'] for c in cells} != {'1', 'X', '2'}:
                    raise ValueError('Incomplete 1X2')
                selections = market['selections']
                if len(selections) != 3 or len({c['selId'] for c in cells}) != 3:
                    raise ValueError('Incomplete selections')
                batch = []
                for cell in cells:
                    if cell['cellType'] != 'SelectionCell':
                        raise ValueError('Unknown cell')
                    selection = selections[str(cell['selId'])]
                    if selection['selId'] != cell['selId'] or selection.get('state', 'ACTIVE') != 'ACTIVE':
                        raise ValueError('Inactive selection')
                    label = cell['cellLabel']
                    if selection['name'] != {'1': f'{home} to Win', 'X': 'Draw', '2': f'{away} to Win'}[label]:
                        raise ValueError('Mismatched selection')
                    price = selection['coeff']['price']
                    n, d = price['n'], price['d']
                    if type(n) is not int or type(d) is not int or n <= 0 or d <= 0:
                        raise ValueError('Invalid fractional odds')
                    batch.append(MarathonQuote(
                        id=f"marathon:{event_id}:{market_id}:{selection['selId']}", event_id=f'marathon:{event_id}',
                        league=league, home_team=home, away_team=away, kickoff=kickoff,
                        market='1X2', selection={'1': home, 'X': 'Uavgjort', '2': away}[label],
                        decimal_odds=1 + n / d, observed_at=now, event_url=marathon_event_url(event)))
                quotes.extend(batch)
            except (KeyError, ValueError, TypeError, OverflowError, OSError):
                skipped += 1
    return quotes, skipped


class FetchError(RuntimeError):
    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


async def request_payload(url=API_URL):
    for attempt in range(3):
        try:
            return await _request_payload_once(url)
        except FetchError as error:
            if not error.retryable or attempt == 2:
                raise
            await asyncio.sleep(1 + attempt)


async def _request_payload_once(url):
    # Standard system curl works with this public endpoint; httpx receives HTTP 403.
    # Fixed URL/headers, no shell, credentials, impersonation or browser session.
    try:
        process = await asyncio.create_subprocess_exec(
            'curl', '--silent', '--show-error', '--fail', '--max-time', '30',
            '-H', 'Accept-Language: en-GB', '-H', 'X-PAN-TARGET: BROWSER',
            '-H', 'X-PAN-SOURCE: REDESIGN_WEB', url,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except OSError as error:
        raise RuntimeError('Marathonbet-henting krever curl installert på backend-maskinen.') from error
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=35)
    except (asyncio.TimeoutError, asyncio.CancelledError) as error:
        if process.returncode is None:
            process.kill()
        await process.communicate()
        if isinstance(error, asyncio.CancelledError):
            raise
        raise FetchError('Marathonbet API brukte for lang tid. Tidligere odds er beholdt.', retryable=True) from error
    if process.returncode:
        # curl can report HTTP failures as either exit 22 or transport exit 56.
        match = re.search(r'returned error: (\d{3})', stderr.decode('utf-8', errors='replace'))
        status = int(match[1]) if match else None
        detail = f'HTTP {status}' if status else {
            5: 'DNS-feil for proxy', 6: 'DNS-feil', 7: 'tilkoblingsfeil',
            28: 'tidsavbrudd', 35: 'TLS-tilkoblingsfeil', 60: 'sertifikatfeil',
        }.get(process.returncode, f'nettverksfeil, curl {process.returncode}')
        retryable = (status in {408, 429, 500, 502, 503, 504} if status else
                     process.returncode in {5, 6, 7, 18, 28, 35, 52, 55, 56, 92})
        raise FetchError(f'Marathonbet API kunne ikke hentes ({detail}). Tidligere odds er beholdt.',
                         retryable=retryable)
    try:
        return json.loads(stdout)
    except (ValueError, UnicodeError) as error:
        raise RuntimeError('Ugyldig JSON fra Marathonbet API. Tidligere odds er beholdt.') from error


def tournament_ids(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('items'), list):
        raise ValueError('Unknown football directory')
    ids = set()
    for item in payload['items']:
        if not isinstance(item, dict) or item.get('sportCode') != 'Football':
            raise ValueError('Invalid football directory entry')
        if item.get('sportItemType') == 'SportItemTournament':
            rows = [item]
        elif item.get('sportItemType') == 'ContainerTournaments' and isinstance(item.get('tournaments'), list):
            rows = item['tournaments']
        else:
            raise ValueError('Unknown football container')
        for row in rows:
            if (not isinstance(row, dict) or row.get('sportCode') != 'Football'
                    or type(row.get('treeId')) is not int or row['treeId'] <= 0):
                raise ValueError('Invalid tournament ID')
            ids.add(row['treeId'])
    return sorted(ids)


# Cache only the directory routing needed for on-demand quote checks.
_tournament_by_id = {}


async def fetch_quotes(*, quote_id=None):
    try:
        async with asyncio.timeout(120):
            if quote_id is not None:
                if quote_id not in _tournament_by_id:
                    raise ValueError('Missing tournament')
                ids = [_tournament_by_id[quote_id]]
            else:
                ids = tournament_ids(await request_payload())
            semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

            async def fetch_tournament(tree_id):
                async with semaphore:
                    payload = await request_payload(API_BASE + f'/tournaments/{tree_id}')
                    if (not isinstance(payload, dict) or payload.get('treeId') != tree_id
                            or payload.get('sportCode') != 'Football'
                            or not isinstance(payload.get('prematchEvents'), list)):
                        raise ValueError('Unknown tournament response')
                    return normalize_api({'items': [{'sportCode': 'Football', 'events': payload['prematchEvents']}]})

            tasks = [asyncio.create_task(fetch_tournament(tree_id)) for tree_id in ids]
            try:
                results = await asyncio.gather(*tasks)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            quotes, skipped = {}, 0
            for parsed, count in results:
                quotes.update((q.id, q) for q in parsed)
                skipped += count
    except (ValueError, TypeError, TimeoutError) as error:
        raise RuntimeError('Marathonbet API kunne ikke levere et komplett, gyldig uttrekk. Tidligere odds er beholdt.') from error
    if not quotes:
        raise RuntimeError('Ingen gyldige kommende fotballodds fra Marathonbet. Tidligere odds er beholdt.')
    if quote_id is None:
        _tournament_by_id.clear()
        _tournament_by_id.update((q.id, tid) for tid, (items, _) in zip(ids, results) for q in items)
    return list(quotes.values()), skipped
