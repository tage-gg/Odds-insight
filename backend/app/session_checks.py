"""Account state is independent from public odds status."""
import asyncio
from datetime import datetime, timezone

from .providers import cloudbet
from . import account_window, exchange
from .account_api import betfair_session, poly_funds, poly_settings, SessionExpired


def now():
    return datetime.now(timezone.utc)


class AccountChecks:
    def __init__(self):
        self.tasks = {}
        self.states = {}
        self.prompted = False
        self.window = asyncio.Lock()

    def busy(self, key):
        return key in self.tasks and not self.tasks[key].done()

    def status(self, key):
        method = ('Cloudbet API' if key == 'cloudbet' else 'Betfair API' if key == 'betfair' else 'Polymarket API'
                  if key == 'polymarket' and all(poly_settings()) else 'Kontovindu')
        return dict(method=method, pending=self.busy(key),
                    **self.states.get(key, dict(message='Ikke kontrollert', checked=None, funds=None)))

    def set(self, key, message, amount=None, currency=None):
        stamp = now()
        funds = dict(amount=str(amount), currency=currency, observed=stamp) if amount is not None else None
        self.states[key] = dict(message=message, checked=stamp, funds=funds)

    def expired(self):
        if not self.busy('betfair') and not self.prompted:
            self.prompted = True
            self.start('betfair', login=True)

    def start(self, key, *, login=False, review=False):
        # A recent browser check can be shared between picks without opening a second window.
        previous = self.states.get(key, {})
        if (review and key in account_window.WEB and self.status(key)['method'] == 'Kontovindu'
                and previous.get('funds') and (now() - previous['checked']).total_seconds() < 60):
            return
        if self.busy(key):
            return
        self.set(key, 'Kontrollerer konto …')
        self.tasks[key] = asyncio.create_task(self._run(key, login))

    async def _run(self, key, login):
        try:
            if key == 'cloudbet':
                funds = await cloudbet.balances()
                if len(funds) == 1:
                    self.set(key, 'Saldo hos Cloudbet', *funds[0])
                elif funds:
                    self.set(key, 'Saldo hos Cloudbet · ' + ' · '.join(f'{a:f} {c}' for a, c in funds))
                else:
                    self.set(key, 'Saldo er null i alle ordinære kontovalutaer.')
                return
            if key == 'betfair':
                if not login and not betfair_session.credentials()[1]:
                    login = True
                if not login:
                    try:
                        async with exchange.client() as api:
                            amount, currency = await exchange.balance(api)
                        self.set(key, 'Tilgjengelig saldo', amount, currency)
                        return
                    except SessionExpired:
                        login = True
                if login:
                    self.prompted = True
                    self.set(key, 'Fullfør innloggingen hos Betfair.')
                    async with self.window:
                        ok = await betfair_session.login()
                    self.set(key, 'Innlogging bekreftet' if ok else 'Innlogging avbrutt')
                    return
            if key == 'polymarket' and all(poly_settings()):
                amount, currency = await poly_funds()
                self.set(key, 'Sikkerhetsstillelse hos Polymarket', amount, currency)
                return
            self.set(key, 'Venter på ledig kontovindu …')
            async with self.window:
                self.set(key, 'Kontrollerer innlogging i eget vindu. Logg inn ved behov og åpne kontomenyen.')
                if key == 'reddice':
                    result = await account_window.check(key, on_status=lambda message: self.set(key, message))
                else:
                    result = await account_window.check(key)
            if result is None:
                self.set(key, 'Vinduet ble lukket før innloggingen kunne bekreftes.')
            else:
                self.set(key, 'Innlogging bekreftet' if result[0] is not None else
                         'Innlogging bekreftet. Saldo kunne ikke verifiseres.', *result)
        except (cloudbet.CloudbetError, account_window.AccountWindowError) as exc:
            self.set(key, str(exc))
        except TimeoutError:
            self.set(key, 'Kontrollen tok for lang tid. Prøv igjen.')
        except Exception:
            self.set(key, 'Kontokontroll mislyktes. Sjekk tilgang og oppsett.')

    async def stop(self):
        for task in self.tasks.values():
            task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        self.tasks.clear()
        self.states.clear()
        self.prompted = False
