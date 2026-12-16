"""One polling loop and at most one interactive BLACK login."""
import asyncio
import os
from contextlib import suppress
from datetime import datetime, timedelta, timezone

from . import black_login, exchange
from .providers import betway, cloudbet, reddice, marathonbet, betinasia, norsk_tipping, polymarket
from .account_api import SessionExpired
from .session_checks import AccountChecks
from .shortlist import shortlist, MAX_AGE


def now():
    return datetime.now(timezone.utc)


def sources():
    active = {'norsk_tipping': ('Norsk Tipping', norsk_tipping),
              'reddice': ('RedDice', reddice), 'marathonbet': ('Marathonbet', marathonbet),
              'polymarket': ('Polymarket', polymarket)}
    if os.getenv('BETWAY_ENABLED', 'true').lower() != 'false':
        active['betway'] = ('Betway', betway)
    if os.getenv('BETINASIA_ENABLED', 'true').lower() != 'false':
        active['betinasia'] = ('BetInAsia BLACK', betinasia)
    if cloudbet.api_key():
        active['cloudbet'] = ('Cloudbet', cloudbet)
    if exchange.credentials()[0]:
        active['betfair'] = ('Betfair Exchange', exchange)
    return active


class Monitor:
    interval = 60
    timeout = 52

    def __init__(self):
        self.task = None
        self.providers = {}
        self.rows = {}
        self.picks = {}
        self.completed = self.next_fetch = self.problem = None
        self.refreshing = False
        self.control = asyncio.Lock()
        self.accounts = AccountChecks()
        self.fetch_locks = {}
        self.login_task = None
        self.prompted = False
        self.login_message = None
        self.black_funds = None

    @property
    def running(self):
        return bool(self.task and not self.task.done())

    @property
    def logging_in(self):
        return self.login_task is not None and not self.login_task.done()

    def request_login(self):
        if not self.running or 'betinasia' not in self.rows:
            return False
        if not self.logging_in:
            self.prompted = True
            self.black_funds = None
            self.picks.pop('betinasia', None)
            self.rows['betinasia'].update(state='Innlogging', error=None)
            self.login_message = 'Fullfør innloggingen i BLACK-vinduet.'
            self.login_task = asyncio.create_task(self._sign_in())
        return True

    async def _sign_in(self):
        row = self.rows['betinasia']
        try:
            async with self.accounts.window:
                verified = await black_login.login(self._record_funds)
            if verified:
                row.update(state='Starting', error=None)
                self.login_message = 'Sesjon lagret. Bekrefter tilgang ved neste oddshenting.'
                return
            self.login_message = 'Innlogging avbrutt. Du kan prøve igjen her.'
        except TimeoutError:
            self.login_message = 'Innloggingen tok for lang tid. Prøv igjen.'
        except black_login.BrowserUnavailable:
            self.login_message = 'Kunne ikke åpne nettleseren. Sjekk at Google Chrome er installert.'
        except Exception:
            self.login_message = 'Kunne ikke fullføre innloggingen. Sjekk tilgang til BLACK og prøv igjen.'
        print(self.login_message, flush=True)
        row.update(state='Error', error=self.login_message)

    def _record_funds(self, amount):
        self.black_funds = dict(amount=amount, currency='EUR', observed=now())

    def status(self):
        return dict(running=self.running, refreshing=self.refreshing, interval=self.interval,
                    completed=self.completed, next_fetch=self.next_fetch, problem=self.problem,
                    sources=list(self.rows.values()), live=bool(exchange.ticket()),
                    black_login_pending=self.logging_in,
                    black_message=self.login_message if self.running and self.rows.get('betinasia', {}).get('state') in ('Starting', 'Innlogging') else None)

    def sync_sources(self):
        self.providers = sources()
        self.rows = {key: self.rows.get(key) or dict(id=key, name=name, state='Starting',
                                                   error=None, updated=None)
                     for key, (name, _) in self.providers.items()}

    async def start(self):
        async with self.control:
            if not self.running:
                self.prompted = False
                self.login_message = None
                self.rows = {}
                self.sync_sources()
                self.completed = self.problem = None
                self.task = asyncio.create_task(self.run())
            return self.status()

    async def stop(self):
        async with self.control:
            if self.task:
                self.task.cancel()
                with suppress(asyncio.CancelledError):
                    await self.task
            if self.login_task:
                self.login_task.cancel()
                with suppress(asyncio.CancelledError):
                    await self.login_task
            await self.accounts.stop()
            self.login_task = self.black_funds = None
            self.task = self.next_fetch = None
            self.refreshing = False
            self.picks = {}
            for row in self.rows.values():
                row.update(state='Stopped', error=None)
            return self.status()

    async def fetch(self, key, adapter, snapshots):
        row = self.rows[key]
        if key == 'betinasia' and self.logging_in:
            return
        login_at_start = self.login_task
        try:
            async with asyncio.timeout(self.timeout):
                async with self.fetch_locks.setdefault(key, asyncio.Lock()):
                    quotes, _ = await adapter.fetch_quotes()
                if key == 'betfair':
                    self.accounts.prompted = False
                stamp = now()
                fresh = [q for q in quotes if stamp - MAX_AGE < q.observed_at <= stamp and q.kickoff > stamp]
                if not fresh:
                    raise RuntimeError('Ingen ferske odds fra kilden.')
                if key == 'betinasia':
                    if login_at_start is not self.login_task:
                        return
                    self.prompted = False
                    self.login_message = None
                snapshots[key] = fresh
                row.update(state='Running', updated=stamp, error=None)
                return
        except cloudbet.NoOdds as exc:
            row.update(state='Ingen odds', error=str(exc))
            return
        except cloudbet.CloudbetError as exc:
            message = str(exc)
        except SessionExpired:
            self.accounts.expired()
            message = 'Betfair krever ny innlogging.'
        except betinasia.LoginRequired:
            if login_at_start is not self.login_task:
                return
            self.black_funds = None
            if not self.prompted and self.request_login():
                return
            message = 'BLACK krever innlogging. Velg «Logg inn på BLACK» for å prøve igjen.'
        except TimeoutError:
            message = 'Tidsavbrudd ved henting.'
        except RuntimeError as exc:
            # Only the fixed adapters' public diagnostics, never raw HTTP responses.
            message = str(exc).split(' Tidligere')[0].split('; tidligere')[0] if str(exc).startswith(
                ('Ingen ', 'RedDice ', 'Norsk Tipping ', 'Marathonbet ', 'BLACK', 'Polymarket', 'Betway', 'Forsinkede ')) else 'Kunne ikke hente odds. Sjekk tilgangen.'
        except Exception:
            message = 'Kilden svarte ikke som forventet.'
        if key == 'betinasia' and login_at_start is not self.login_task:
            return
        row.update(state='Error', error=message)

    async def run(self):
        while True:
            started = asyncio.get_running_loop().time()
            self.next_fetch = now() + timedelta(seconds=self.interval)
            self.refreshing = True
            self.picks = {}
            if self.completed is not None:
                self.sync_sources()
            snapshots = {}
            await asyncio.gather(*(self.fetch(key, adapter, snapshots)
                                   for key, (_, adapter) in self.providers.items()))
            try:
                self.picks = await asyncio.to_thread(shortlist, snapshots, now(), exchange.commission())
                self.problem = None
            except Exception:
                self.problem = 'Sammenligningen feilet. Prøver igjen neste runde.'
            snapshots.clear()
            self.completed = now()
            self.refreshing = False
            await asyncio.sleep(max(0, started + self.interval - asyncio.get_running_loop().time()))

    def current(self, key):
        stamp = now()
        return [p for p in self.picks.get(key, []) if p['expires'] > stamp] if self.running else []


monitor = Monitor()
