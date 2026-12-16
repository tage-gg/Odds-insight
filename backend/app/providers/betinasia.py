"""Read-only BLACK cpricefeed adapter. Uses an explicitly verified CA bundle on macOS as well as Linux."""
import asyncio
import json
import logging
import os
import ssl
from tempfile import NamedTemporaryFile

import certifi
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

from .reddice import ReddiceQuote
from dotenv import dotenv_values
from ..config import DATA_DIR, ENV_PATH

URL = 'https://black.betinasia.com/sportsbook'
WS_URL = 'wss://black.betinasia.com/cpricefeed/'
WATCH_BATCH_SIZE = 50
TOKEN_FILE = DATA_DIR / 'accounts' / 'betinasia' / 'session_token'


class LoginRequired(RuntimeError):
    """Only explicit session failures should prompt an interactive sign-in."""


def session_denied(reason):
    if not isinstance(reason, str):
        return False
    normalized = reason.strip().casefold().replace('_', ' ').replace('-', ' ')
    return normalized in {'unauthorized', 'unauthorised', 'not authenticated', 'not logged in',
                          'invalid session', 'session expired', 'expired session', 'invalid token',
                          'token expired', 'expired token', 'authentication required', 'login required'}


class BetInAsiaQuote(ReddiceQuote):
    source_url: str = URL


def session_token():
    """Read the latest locally supplied session without restarting the monitor."""
    try:
        token = TOKEN_FILE.read_text(encoding='utf-8').strip()
        if valid_token(token):
            return token
    except (OSError, UnicodeError):
        pass
    try:
        token = os.getenv('BETINASIA_SESSION_TOKEN')
        if token is None:
            token = dotenv_values(ENV_PATH, interpolate=False).get('BETINASIA_SESSION_TOKEN')
        token = (token or '').strip()
        return token if valid_token(token) else ''
    except (OSError, UnicodeError):
        return ''


def valid_token(token):
    return bool(token and len(token) <= 4096 and not any(char.isspace() for char in token)
                and not token.startswith('demo-') and token != 'REDACTED')


def token_from_websocket(url):
    """Accept only the token from BLACK's own authenticated price stream."""
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != 'wss' or parsed.hostname != 'black.betinasia.com'
                or parsed.path != '/cpricefeed/' or parsed.port not in (None, 443)
                or parsed.username or parsed.password):
            return ''
        values = parse_qs(parsed.query).get('token', [])
        return values[0] if len(values) == 1 and valid_token(values[0]) else ''
    except ValueError:
        return ''


def save_session_token(token):
    if not valid_token(token):
        raise ValueError('Ugyldig BLACK-token.')
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(mode='w', dir=TOKEN_FILE.parent, delete=False) as temporary:
        try:
            temporary.write(token + '\n')
            temporary.close()
            os.replace(temporary.name, TOKEN_FILE)
        finally:
            if os.path.exists(temporary.name):
                os.unlink(temporary.name)


def upcoming(event, now):
    if not isinstance(event, dict) or event.get('event_type') != 'normal' or event.get('ir_status') not in (None, {}):
        return False
    try:
        kickoff = datetime.fromisoformat(event['start_ts'].replace('Z', '+00:00'))
        return kickoff.tzinfo is not None and now < kickoff <= now + timedelta(days=180)
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


class PriceStream:
    """Retain only football event metadata and wdw prices, never account/API messages."""
    def __init__(self):
        self.events = {}
        self.offers = {}
        self.synced = False

    def apply(self, messages, now=None):
        now = now or datetime.now(timezone.utc)
        if not isinstance(messages, list):
            raise ValueError('Invalid stream frame')
        ok = False
        for message in messages:
            if not isinstance(message, list) or not message:
                raise ValueError('Invalid stream message')
            kind = message[0]
            if kind == 'error':
                if any(session_denied(part) for part in message[1:]):
                    raise LoginRequired('BLACK krever ny innlogging.')
                raise ValueError('Stream error')
            if kind == 'synced':
                self.synced = True
            elif kind == 'ok':
                ok = True
            elif kind == 'event':
                if len(message) != 3 or not isinstance(message[1], list) or len(message[1]) != 2:
                    raise ValueError('Invalid event message')
                sport, event_id = message[1]
                if sport != 'fb':
                    continue
                if not isinstance(event_id, str):
                    raise ValueError('Invalid event ID')
                event = message[2]
                if event is None:
                    self.events.pop(event_id, None)
                    self.offers.pop(event_id, None)
                    continue
                if not isinstance(event, dict):
                    raise ValueError('Invalid event')
                # Whitelist public fields; do not retain arbitrary payload data.
                self.events[event_id] = {k: event[k] for k in (
                    'event_type', 'start_ts', 'competition_id', 'competition_name', 'home', 'away', 'ir_status') if k in event}
                if not upcoming(self.events[event_id], now):
                    self.offers.pop(event_id, None)
            elif kind == 'offers_hcap':
                if len(message) < 3 or not isinstance(message[1], list) or len(message[1]) != 3:
                    raise ValueError('Invalid offer message')
                competition_id, sport, event_id = message[1]
                if sport != 'fb':
                    continue
                if not isinstance(event_id, str):
                    raise ValueError('Invalid offer event ID')
                payload = message[2]
                if payload is None:
                    self.offers.pop(event_id, None)
                elif not isinstance(payload, dict):
                    raise ValueError('Invalid odds payload')
                elif 'wdw' in payload:
                    # Other-market deltas leave wdw intact; explicit null removes it.
                    self.offers[event_id] = (competition_id, payload['wdw'], now)
            # api (pmm, orders, balance), other sports and market variants are ignored.
        return ok

    def watch_list(self, now=None):
        now = now or datetime.now(timezone.utc)
        eligible = [(event_id, e) for event_id, e in self.events.items()
                    if upcoming(e, now) and type(e.get('competition_id')) is int]
        eligible.sort(key=lambda pair: (pair[1]['start_ts'], pair[0]))
        return [[e['competition_id'], 'fb', event_id] for event_id, e in eligible]

    def quotes(self, selected, now=None):
        now = now or datetime.now(timezone.utc)
        quotes, skipped = [], 0
        for _, _, event_id in selected:
            try:
                e = self.events[event_id]
                if not upcoming(e, now):
                    raise ValueError('Not upcoming')
                competition_id, market, observed_at = self.offers[event_id]
                if competition_id != e['competition_id'] or not now - timedelta(minutes=5) < observed_at <= now:
                    raise ValueError('Mismatched or stale offer')
                if not isinstance(market, list) or len(market) != 2 or market[0] is not None:
                    raise ValueError('Not unhandicapped wdw')
                outcomes = market[1]
                if not isinstance(outcomes, list) or len(outcomes) != 3 or any(not isinstance(o, list) or len(o) != 2 for o in outcomes):
                    raise ValueError('Incomplete market')
                prices = dict(outcomes)
                if set(prices) != {'h', 'd', 'a'} or any(type(p) not in (float, int) for p in prices.values()):
                    raise ValueError('Invalid prices')
                home, away, league = e['home'], e['away'], e['competition_name']
                if not all(isinstance(v, str) and v.strip() for v in (home, away, league)) or home == away:
                    raise ValueError('Invalid fixture')
                batch = [BetInAsiaQuote(
                    id=f'black:{event_id}:{side}', event_id=f'black:{event_id}', league=league,
                    home_team=home, away_team=away, kickoff=e['start_ts'], market='1X2',
                    selection={'h': home, 'd': 'Uavgjort', 'a': away}[side],
                    decimal_odds=prices[side], observed_at=observed_at) for side in ('h', 'd', 'a')]
                quotes.extend(batch)
            except (KeyError, ValueError, TypeError):
                skipped += 1
        return quotes, skipped


async def collect(socket):
    state = PriceStream()
    while not state.synced:
        state.apply(json.loads(await socket.recv()))
    selected = state.watch_list()
    if not selected:
        raise RuntimeError('BLACK-strømmen ga ingen kommende fotballkamper.')
    # Subscribe in bounded batches, retaining each batch's observed prices.
    # Wait for acknowledgement before advancing; failure aborts the snapshot.
    for offset in range(0, len(selected), WATCH_BATCH_SIZE):
        batch = selected[offset:offset + WATCH_BATCH_SIZE]
        for _, _, event_id in batch:
            state.offers.pop(event_id, None)
        await socket.send(json.dumps(['watch_hcaps', batch]))
        while True:
            if state.apply(json.loads(await socket.recv())):
                break
    quotes, skipped = state.quotes(selected)
    if not quotes:
        raise RuntimeError('BLACK-strømmen ga ingen gyldige kommende fulltid 1X2-priser.')
    return quotes, skipped


async def _snapshot(token):
    from websockets.asyncio.client import connect
    logger = logging.Logger('black-private-transport')
    logger.disabled = True
    async with connect(WS_URL + '?' + urlencode({'token': token, 'lang': 'en'}),
                       origin='https://black.betinasia.com',
                       ssl=ssl.create_default_context(cafile=certifi.where()), open_timeout=15,
                       close_timeout=3, max_size=8 * 1024 * 1024, logger=logger) as socket:
        return await collect(socket)


async def fetch_quotes():
    from websockets.exceptions import ConnectionClosed, InvalidStatus
    token = session_token()
    if not token:
        raise LoginRequired('BLACK mangler en innlogget sesjon.')
    try:
        async with asyncio.timeout(120):
            try:
                return await _snapshot(token)
            except (ssl.SSLCertVerificationError, TimeoutError):
                raise
            except Exception:
                # A login may have completed during the request. Never retry the same token.
                latest = session_token()
                if not latest or latest == token:
                    raise
            return await _snapshot(latest)
    except ssl.SSLCertVerificationError:
        raise RuntimeError('BLACK: TLS-sertifikatet kunne ikke verifiseres. Oppdater certifi.') from None
    except TimeoutError:
        raise RuntimeError('BLACK: tilkobling eller synkronisering tok for lang tid.') from None
    except LoginRequired:
        raise
    except ConnectionClosed as exc:
        if exc.rcvd and (exc.rcvd.code in (4001, 4401, 4403) or session_denied(exc.rcvd.reason)):
            raise LoginRequired('BLACK krever ny innlogging.') from None
        raise RuntimeError('BLACK lukket prisforbindelsen. Sjekk sesjonen hvis feilen fortsetter.') from None
    except InvalidStatus as exc:
        if exc.response.status_code in (401, 403):
            raise LoginRequired('BLACK avviste tilgangen.') from None
        raise RuntimeError('BLACK avviste prisforbindelsen.') from None
    except Exception:
        raise RuntimeError('BLACK-henting feilet eller ga ufullstendige data. Kontroller lokal sesjon.') from None
