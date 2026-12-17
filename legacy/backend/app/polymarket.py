"""Persist Polymarket public API snapshots for the shared pre-match analysis."""
import asyncio
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException
from .database import database
from .providers.polymarket import PolymarketQuote, fetch_quotes
from .reddice import is_fresh

router = APIRouter(prefix='/api/polymarket', tags=['Polymarket'])
refresh_lock = asyncio.Lock()


def utcnow():
    return datetime.now(timezone.utc)


@router.get('/odds')
def odds():
    now = utcnow()
    with database() as connection:
        quotes = [PolymarketQuote.model_validate_json(row['payload'])
                  for row in connection.execute('SELECT payload FROM polymarket_quotes')]
        status = connection.execute('SELECT * FROM polymarket_sync WHERE id = 1').fetchone()
    return {'quotes': [dict(q.model_dump(mode='json'), stale=not is_fresh(q, now))
                       for q in sorted(quotes, key=lambda q: (q.kickoff, q.event_id, q.market, q.selection))],
            'status': dict(status) if status else None,
            'coverage': 'Fotball · kommende kamper · fulltid 1X2 · kjøpspris etter takergebyr',
            'checked_at': now.isoformat()}


@router.post('/refresh')
async def refresh():
    if refresh_lock.locked():
        raise HTTPException(409, 'En Polymarket-henting kjører allerede.')
    async with refresh_lock:
        now = utcnow()
        with database() as connection:
            status = connection.execute('SELECT * FROM polymarket_sync WHERE id = 1').fetchone()
            if status and status['last_attempt'] and now - datetime.fromisoformat(status['last_attempt']) < timedelta(seconds=60):
                raise HTTPException(429, 'Vent minst ett minutt mellom Polymarket-hentinger.')
            connection.execute('INSERT INTO polymarket_sync(id, last_attempt) VALUES (1, ?) '
                               'ON CONFLICT(id) DO UPDATE SET last_attempt=excluded.last_attempt', (now.isoformat(),))
        try:
            quotes, skipped = await fetch_quotes()
            with database() as connection:
                # Replace the overview atomically: removed/suspended prices disappear.
                connection.execute('DELETE FROM polymarket_quotes')
                connection.executemany('INSERT INTO polymarket_quotes(id, payload) VALUES (?, ?)',
                                       [(q.id, q.model_dump_json()) for q in quotes])
                connection.execute('UPDATE polymarket_sync SET last_success=?, error=NULL, skipped=? WHERE id=1',
                                   (utcnow().isoformat(), skipped))
        except RuntimeError as error:
            with database() as connection:
                connection.execute('UPDATE polymarket_sync SET error=? WHERE id=1', (str(error),))
            raise HTTPException(502, str(error)) from error
    return odds()

