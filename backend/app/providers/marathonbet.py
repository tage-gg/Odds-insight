"""Public Marathonbet prematch JSON. No account credentials or browser required."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

from .reddice import ReddiceQuote

URL = 'https://new.marathonbet.com/en/betting'
API_URL = 'https://new.marathonbet.com/eag/event-line/api/v1/sports/top-events/prematch'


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
                        decimal_odds=1 + n / d, observed_at=now))
                quotes.extend(batch)
            except (KeyError, ValueError, TypeError, OverflowError, OSError):
                skipped += 1
    return quotes, skipped


async def request_payload():
    # Standard system curl works with this public endpoint; httpx receives HTTP 403.
    # Fixed URL/headers, no shell, credentials, impersonation or browser session.
    try:
        process = await asyncio.create_subprocess_exec(
            'curl', '--silent', '--show-error', '--fail', '--max-time', '30',
            '-H', 'Accept-Language: en-GB', '-H', 'X-PAN-TARGET: BROWSER',
            '-H', 'X-PAN-SOURCE: REDESIGN_WEB', API_URL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except OSError as error:
        raise RuntimeError('Marathonbet-henting krever curl installert på backend-maskinen.') from error
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=35)
    except (asyncio.TimeoutError, asyncio.CancelledError) as error:
        if process.returncode is None:
            process.kill()
        await process.communicate()
        if isinstance(error, asyncio.CancelledError):
            raise
        raise RuntimeError('Marathonbet API brukte for lang tid. Tidligere odds er beholdt.') from error
    if process.returncode:
        raise RuntimeError('Marathonbet API kunne ikke hentes. Tidligere odds er beholdt.')
    try:
        return json.loads(stdout)
    except (ValueError, UnicodeError) as error:
        raise RuntimeError('Ugyldig JSON fra Marathonbet API. Tidligere odds er beholdt.') from error


async def fetch_quotes():
    payload = await request_payload()
    try:
        quotes, skipped = normalize_api(payload)
    except ValueError as error:
        raise RuntimeError('Ukjent Marathonbet API-format. Tidligere odds er beholdt.') from error
    if not quotes:
        raise RuntimeError('Ingen gyldige kommende fotballodds fra Marathonbet. Tidligere odds er beholdt.')
    return quotes, skipped
