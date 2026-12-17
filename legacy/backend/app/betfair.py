"""Own the continuous Betfair reader independently of the polling round."""
import asyncio
from contextlib import suppress

from fastapi import APIRouter

from .database import database
from .providers.betfair import credentials, stream_once, utcnow, REFERENCE_MAX_AGE, BetfairError
from .providers.reddice import ReddiceQuote

router = APIRouter(prefix='/api/betfair', tags=['Betfair Exchange'])


def save(quotes):
    with database() as connection:
        connection.execute('DELETE FROM betfair_quotes')
        connection.executemany('INSERT INTO betfair_quotes VALUES (?, ?)',
                               [(q.id, q.model_dump_json()) for q in quotes])
        connection.execute('INSERT INTO betfair_sync(id,last_success,error) VALUES (1,?,NULL) '
                           'ON CONFLICT(id) DO UPDATE SET last_success=excluded.last_success,error=NULL',
                           (utcnow().isoformat(),))


def invalidate(error):
    with database() as connection:
        # A broken connection cannot confirm withdrawals/suspensions. Fail closed.
        connection.execute('DELETE FROM betfair_quotes')
        connection.execute('INSERT INTO betfair_sync(id,error) VALUES (1,?) '
                           'ON CONFLICT(id) DO UPDATE SET error=excluded.error', (error,))


class BetfairStream:
    def __init__(self):
        self.task = None

    def start(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.run())

    async def stop(self):
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None
            invalidate('Betfair-strømmen er stoppet.')

    async def run(self):
        retry = 1
        while True:
            with database() as connection:
                connection.execute('INSERT INTO betfair_sync(id,last_attempt) VALUES (1,?) '
                    'ON CONFLICT(id) DO UPDATE SET last_attempt=excluded.last_attempt', (utcnow().isoformat(),))
            invalidate('Kobler til Betfair-strømmen.')
            try:
                await stream_once(save)
                retry = 1
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # Only explicit adapter errors contain safe, user-facing text.
                message = str(error) if isinstance(error, BetfairError) else 'Betfair-strømmen er utilgjengelig. Kontroller nettverk, appnøkkel og sesjon.'
                invalidate(message)
                await asyncio.sleep(retry)
                retry = min(retry * 2, 60)


stream = BetfairStream()


@router.get('/odds')
def odds():
    now = utcnow()
    with database() as connection:
        quotes = [ReddiceQuote.model_validate_json(row['payload']) for row in connection.execute('SELECT payload FROM betfair_quotes')]
        status = connection.execute('SELECT * FROM betfair_sync WHERE id=1').fetchone()
    return dict(reference_only=True, configured=all(credentials()),
                running=stream.task is not None and not stream.task.done(),
                status=dict(status) if status else None, checked_at=now.isoformat(),
                coverage='Fotball · neste 7 dager · opptil 1000 nærmeste MATCH_ODDS-markeder · back-odds før kommisjon · kun referanse',
                quotes=[dict(q.model_dump(mode='json'), stale=not (q.kickoff > now and now - REFERENCE_MAX_AGE < q.observed_at <= now)) for q in quotes])


@router.post('/refresh')
async def refresh():
    stream.start()
    return odds()


@router.post('/stop')
async def stop():
    await stream.stop()
    return odds()
