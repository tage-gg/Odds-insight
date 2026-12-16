"""Provider-authorized API session and read-only account operations."""
import asyncio
import base64
from decimal import Decimal
import hmac
import os
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx


class SessionExpired(RuntimeError):
    pass


def poly_settings():
    return tuple(os.getenv('POLYMARKET_' + name, '').strip() for name in
                 ('ADDRESS', 'API_KEY', 'API_SECRET', 'PASSPHRASE', 'SIGNATURE_TYPE'))


async def poly_funds():
    """Only L2 credentials. No wallet signing or private key."""
    address, key, secret, phrase, sig_type = poly_settings()
    if (not all((key, secret, phrase)) or not re.fullmatch('0x[0-9a-fA-F]{40}', address)
            or sig_type not in ('0', '1', '2', '3')):
        raise ValueError()
    path = '/balance-allowance'
    stamp = str(int(time.time()))
    signature = hmac.digest(base64.b64decode(secret, altchars=b'-_', validate=True),
                            (stamp + 'GET' + path).encode(), 'sha256')
    headers = {'POLY_ADDRESS': address, 'POLY_TIMESTAMP': stamp,
               'POLY_SIGNATURE': base64.urlsafe_b64encode(signature).decode(),
               'POLY_API_KEY': key, 'POLY_PASSPHRASE': phrase}
    async with httpx.AsyncClient(timeout=8) as api:
        response = await api.get('https://clob.polymarket.com' + path, headers=headers,
                                 params={'asset_type':'COLLATERAL', 'signature_type':sig_type})
        response.raise_for_status()
        raw = str(response.json()['balance'])
    if not re.fullmatch('[0-9]{1,26}', raw):
        raise ValueError()
    return format(Decimal(raw).scaleb(-6), 'f'), 'pUSD'


class BetfairSession:
    """Betfair global desktop SSO. Interactive sessions stay in memory."""
    def __init__(self):
        self.token = None
        self.checked = 0

    def credentials(self):
        token = self.token if self.token is not None else os.getenv('BETFAIR_SESSION_TOKEN', '').strip()
        return os.getenv('BETFAIR_APP_KEY', '').strip(), token

    async def refresh(self, candidate=None):
        key, current = self.credentials()
        token = candidate or current
        if not key or not token:
            raise SessionExpired()
        if not candidate and time.monotonic() - self.checked < 900 and self.checked:
            return
        async with httpx.AsyncClient(timeout=8) as api:
            response = await api.get('https://identitysso.betfair.com/api/keepAlive',
                headers={'Accept':'application/json', 'X-Application':key, 'X-Authentication':token})
            result = response.json()
        if result.get('error') in ('NO_SESSION','INVALID_SESSION_INFORMATION','INVALID_SESSION_TOKEN'):
            raise SessionExpired()
        response.raise_for_status()
        value = result.get('token')
        if result.get('status') != 'SUCCESS' or not isinstance(value,str) or not value:
            raise ValueError()
        if current == self.credentials()[1]:
            self.token = value
            self.checked = time.monotonic()

    async def login(self):
        from playwright.async_api import async_playwright
        key, _ = self.credentials()
        if not key:
            raise ValueError()
        callback = 'https://www.betfair.com/'
        start = 'https://identitysso.betfair.com/view/login?' + urlencode(
            {'product':key, 'url':callback.rstrip('/')})
        async with async_playwright() as driver:
            options = {'headless':False, 'chromium_sandbox':True}
            if not os.path.isfile(driver.chromium.executable_path):
                options['channel'] = 'chrome'
            browser = await driver.chromium.launch(**options)
            try:
                page = await browser.new_page(accept_downloads=False, service_workers='block')
                done = asyncio.get_running_loop().create_future()

                async def complete(route):
                    request = route.request
                    origin = urlsplit(request.frame.url)
                    if (request.method != 'POST' or request.frame != page.main_frame or
                            origin.scheme != 'https' or origin.netloc != 'identitysso.betfair.com'):
                        await route.continue_()
                        return
                    values = parse_qs(request.post_data or '').get('ssoid', [])
                    await route.fulfill(status=200, body='Betfair login received.')
                    if len(values) == 1 and not done.done():
                        done.set_result(values[0])

                await page.route(callback, complete)
                await page.goto(start, wait_until='commit')
                async with asyncio.timeout(600):
                    while not done.done():
                        if page.is_closed():
                            return False
                        await asyncio.wait([done], timeout=1)
                    await self.refresh(done.result())
                    return True
            finally:
                await browser.close()


betfair_session = BetfairSession()
