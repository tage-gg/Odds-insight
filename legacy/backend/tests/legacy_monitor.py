"""One server-owned polling loop. Never requests The Odds API."""
import asyncio
import threading
from contextlib import suppress
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from backend.app import reddice, marathonbet, betinasia, norsk_tipping, coolbet, betway, polymarket, pinnacle, betfair
from backend.app.marathonbet_bot import scan_once as scan_marathonbet_bot

router = APIRouter(prefix='/api/monitor', tags=['Direct bookmaker monitoring'])


class Monitor:
    interval_seconds = 60

    def __init__(self):
        self.task = None
        self.bot_task = None
        self.bot_cancel = threading.Event()
        self.refreshing = False
        self.last_completed_at = None
        self.errors = {}
        self.waiting = {}
        self.successful_sources = []
        self.pending_sources = []

    def status(self):
        return dict(running=self.task is not None and not self.task.done(), refreshing=self.refreshing,
                    interval_seconds=self.interval_seconds, last_completed_at=self.last_completed_at,
                    errors=self.errors, waiting=self.waiting, successful_sources=self.successful_sources,
                    pending_sources=self.pending_sources)

    def start(self):
        if self.task is None or self.task.done():
            self.bot_cancel.clear()
            betfair.stream.start()
            self.task = asyncio.create_task(self.run())
        return self.status()

    async def stop(self):
        self.bot_cancel.set()
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
        self.task = None
        if self.bot_task:
            # Thread cancellation cannot interrupt an irreversible browser click.
            # Wait for the adapter to reach a checked stop point or finish.
            await self.bot_task
        self.bot_task = None
        await betfair.stream.stop()
        await coolbet.close_browser()
        return self.status()

    async def scan_bot(self):
        try:
            await asyncio.to_thread(scan_marathonbet_bot, cancel_event=self.bot_cancel)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.errors['Marathonbet bot'] = 'Beregning feilet. Se backend-diagnostikk.'

    async def run(self):
        providers = [('RedDice', reddice), ('Marathonbet', marathonbet),
                     ('BLACK', betinasia), ('Norsk Tipping', norsk_tipping), ('Coolbet', coolbet), ('Betway', betway), ('Polymarket', polymarket), ('Pinnacle', pinnacle)]
        while True:
            self.refreshing = True
            self.errors, self.waiting, self.successful_sources = {}, {}, []
            self.pending_sources = [name for name, _ in providers]
            async def fetch_one(name, provider):
                try:
                    return name, await provider.refresh()
                except Exception as error:
                    return name, error

            tasks = [asyncio.create_task(fetch_one(name, provider)) for name, provider in providers]
            try:
                for completed in asyncio.as_completed(tasks):
                    name, result = await completed
                    self.pending_sources.remove(name)
                    if isinstance(result, HTTPException) and result.status_code in (409, 429):
                        self.waiting[name] = ('Fetch already in progress.' if result.status_code == 409 else
                                         'Waiting for the one-minute fetch interval.')
                    elif isinstance(result, HTTPException) and result.status_code == 502:
                        # These provider handlers return sanitized user-facing errors.
                        self.errors[name] = result.detail if isinstance(result.detail, str) else 'Source unavailable.'
                    elif isinstance(result, BaseException):
                        self.errors[name] = 'Unexpected fetch error. See backend diagnostics.'
                    else:
                        self.successful_sources.append(name)
                self.last_completed_at = datetime.now(timezone.utc).isoformat()
                if self.bot_task is None or self.bot_task.done():
                    self.bot_task = asyncio.create_task(self.scan_bot())
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                self.pending_sources = []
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
