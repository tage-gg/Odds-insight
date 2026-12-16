"""Persist validated Coolbet direct football snapshots."""
from datetime import datetime, timedelta, timezone
import asyncio

from fastapi import APIRouter, HTTPException
from .providers.coolbet import CoolbetMatch, fetch_matches, close_browser

from .database import database
from .providers.reddice import ReddiceQuote
from .reddice import is_fresh

URL = 'https://www.coolbet.com/en/sports/football'
refresh_lock = asyncio.Lock()
router = APIRouter(prefix='/api/coolbet', tags=['Coolbet'])



def store_snapshot(matches: list[CoolbetMatch], observed_at: datetime, *, now=None):
    """Atomically replace a complete normalized snapshot, including a verified empty one.

    Call only after a transport/parser validates the entire upstream response
    and its pagination. Failed or partial downloads must never invoke this function.
    """
    now = now or datetime.now(timezone.utc)
    if observed_at.tzinfo is None or not now - timedelta(minutes=5) < observed_at <= now:
        raise ValueError('Coolbet snapshot must be timezone-aware and less than five minutes old')
    quotes, events = [], set()
    for match in matches:
        if match.event_id in events or not now < match.kickoff <= now + timedelta(days=180):
            raise ValueError('Duplicate event or invalid prematch kickoff')
        events.add(match.event_id)
        for outcome, selection, price in [('home', match.home_team, match.home_odds),
                                           ('draw', 'Uavgjort', match.draw_odds),
                                           ('away', match.away_team, match.away_odds)]:
            quotes.append(ReddiceQuote(
                id=f'coolbet:{match.event_id}:{match.market_id}:{outcome}', event_id=f'coolbet:{match.event_id}',
                league=match.league, home_team=match.home_team, away_team=match.away_team,
                kickoff=match.kickoff, market='1X2', selection=selection, decimal_odds=price,
                observed_at=observed_at, source_url=URL))
    with database() as connection:
        connection.execute('BEGIN IMMEDIATE')
        previous = connection.execute('SELECT last_success FROM coolbet_sync WHERE id=1').fetchone()
        if previous and previous['last_success'] and datetime.fromisoformat(previous['last_success']) > observed_at:
            raise ValueError('Coolbet snapshot is older than the stored snapshot')
        connection.execute('DELETE FROM coolbet_quotes')
        connection.executemany('INSERT INTO coolbet_quotes VALUES (?, ?)', [(q.id, q.model_dump_json()) for q in quotes])
        connection.execute('INSERT INTO coolbet_sync(id, last_success) VALUES (1, ?) '
                           'ON CONFLICT(id) DO UPDATE SET last_success=excluded.last_success, error=NULL',
                           (observed_at.isoformat(),))
    return len(quotes)


@router.get('/odds')
def odds():
    now = datetime.now(timezone.utc)
    with database() as connection:
        quotes = [ReddiceQuote.model_validate_json(row['payload'])
                  for row in connection.execute('SELECT payload FROM coolbet_quotes')]
        sync = connection.execute('SELECT * FROM coolbet_sync WHERE id=1').fetchone()
    return {'quotes': [dict(q.model_dump(mode='json'), stale=not is_fresh(q, now)) for q in quotes],
            'status': dict(sync) if sync else None,
            'automatic_fetch_available': True,
            'integration_status': 'Automatic background browser; see latest fetch status',
            'transport': 'browser',
            'coverage': 'Football overview · first six categories · upcoming full-time 1X2',
            'checked_at': now.isoformat()}


@router.post('/refresh')
async def refresh():
    if refresh_lock.locked():
        raise HTTPException(409, 'En Coolbet-henting kjører allerede.')
    async with refresh_lock:
        now = datetime.now(timezone.utc)
        with database() as connection:
            status = connection.execute('SELECT last_attempt FROM coolbet_sync WHERE id=1').fetchone()
            if status and status['last_attempt'] and now - datetime.fromisoformat(status['last_attempt']) < timedelta(seconds=60):
                raise HTTPException(429, 'Vent minst ett minutt mellom Coolbet-hentinger.')
            connection.execute('INSERT INTO coolbet_sync(id, last_attempt) VALUES (1, ?) '
                               'ON CONFLICT(id) DO UPDATE SET last_attempt=excluded.last_attempt', (now.isoformat(),))
        try:
            matches, observed_at, skipped = await fetch_matches()
            store_snapshot(matches, observed_at)
            with database() as connection:
                connection.execute('UPDATE coolbet_sync SET skipped=? WHERE id=1', (skipped,))
        except (RuntimeError, ValueError) as error:
            with database() as connection:
                connection.execute('UPDATE coolbet_sync SET error=? WHERE id=1', (str(error),))
            raise HTTPException(502, str(error)) from None
    return odds()
