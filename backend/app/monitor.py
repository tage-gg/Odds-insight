"""One server-owned polling loop. Never requests The Odds API."""
import asyncio
from contextlib import suppress
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from . import reddice, marathonbet, betinasia, norsk_tipping, coolbet, betway, polymarket, pinnacle, betfair

router = APIRouter(prefix='/api/monitor', tags=['Direct bookmaker monitoring'])


class Monitor:
    interval_seconds = 60

    def __init__(self):
        self.task = None
        self.refreshing = False
        self.last_completed_at = None
        self.errors = {}
        self.waiting = {}
        self.successful_sources = []

    def status(self):
        return dict(running=self.task is not None and not self.task.done(), refreshing=self.refreshing,
                    interval_seconds=self.interval_seconds, last_completed_at=self.last_completed_at,
                    errors=self.errors, waiting=self.waiting, successful_sources=self.successful_sources)

    def start(self):
        if self.task is None or self.task.done():
            betfair.stream.start()
            self.task = asyncio.create_task(self.run())
        return self.status()

    async def stop(self):
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
        self.task = None
        await betfair.stream.stop()
        await coolbet.close_browser()
        return self.status()

    async def run(self):
        providers = [('RedDice', reddice), ('Marathonbet', marathonbet),
                     ('BLACK', betinasia), ('Norsk Tipping', norsk_tipping), ('Coolbet', coolbet), ('Betway', betway), ('Polymarket', polymarket), ('Pinnacle', pinnacle)]
        while True:
            self.refreshing = True
            try:
                results = await asyncio.gather(*(provider.refresh() for _, provider in providers), return_exceptions=True)
                errors, waiting, successful = {}, {}, []
                for (name, _), result in zip(providers, results):
                    if isinstance(result, HTTPException) and result.status_code in (409, 429):
                        waiting[name] = ('Fetch already in progress.' if result.status_code == 409 else
                                         'Waiting for the one-minute fetch interval.')
                    elif isinstance(result, HTTPException) and result.status_code == 502:
                        # These provider handlers return sanitized user-facing errors.
                        errors[name] = result.detail if isinstance(result.detail, str) else 'Source unavailable.'
                    elif isinstance(result, BaseException):
                        errors[name] = 'Unexpected fetch error. See backend diagnostics.'
                    else:
                        successful.append(name)
                self.errors, self.waiting, self.successful_sources = errors, waiting, successful
                self.last_completed_at = datetime.now(timezone.utc).isoformat()
            finally:
                self.refreshing = False
            await asyncio.sleep(self.interval_seconds)


monitor = Monitor()


@router.get('')
def status():
    return monitor.status()


@router.post('/start')
async def start():
    return monitor.start()


@router.post('/stop')
async def stop():
    return await monitor.stop()
