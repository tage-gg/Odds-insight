"""An automatically managed, isolated browser for Coolbet sports requests.

No personal browser profile, HAR cookies, saved login or external debugging port.
The page's own browser context performs same-origin requests with its live session.
"""
import asyncio
from contextlib import suppress
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from .coolbet import CATEGORY_URL, ODDS_URL, PARAMS, MAX_MARKETS_PER_REQUEST, select_markets, join_prices

PAGE_URL = 'https://www.coolbet.com/en/sports/football'
ORIGIN = 'https://www.coolbet.com'

# This script runs on the Coolbet page. It returns only sports JSON / status,
# never cookies, storage, headers or the text of login/challenge pages.
FETCH_JSON = """async ({url, body}) => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
        const response = await fetch(url, {
            method: body === null ? 'GET' : 'POST',
            credentials: 'same-origin', cache: 'no-store',
            headers: body === null ? {Accept: 'application/json'} :
                {Accept: 'application/json', 'Content-Type': 'application/json'},
            ...(body === null ? {} : {body: JSON.stringify(body)}),
            signal: controller.signal,
        });
        if (!response.ok) return {status: response.status, data: null};
        try { return {status: response.status, data: await response.json()}; }
        catch { return {status: response.status, data: null}; }
    } finally { clearTimeout(timeout); }
}"""


class BrowserAccessError(RuntimeError):
    pass


class CoolbetBrowser:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.driver = None
        self.browser = None
        self.page = None

    async def _close(self):
        browser, driver = self.browser, self.driver
        self.page = self.browser = self.driver = None
        if browser:
            with suppress(Exception):
                await browser.close()
        if driver:
            with suppress(Exception):
                await driver.stop()

    async def close(self):
        async with self.lock:
            await self._close()

    async def _start(self):
        if self.browser and self.browser.is_connected() and self.page and not self.page.is_closed():
            return
        await self._close()
        try:
            from playwright.async_api import async_playwright
            self.driver = await async_playwright().start()
            self.browser = await self.driver.chromium.launch(
                headless=True, channel='chromium', chromium_sandbox=True,
                timeout=30000,
            )
            context = await self.browser.new_context(locale='en-GB', accept_downloads=False)
            self.page = await context.new_page()
            self.page.set_default_timeout(20000)
            response = await self.page.goto(PAGE_URL, wait_until='load', timeout=30000)
            current = urlsplit(self.page.url)
            if current.scheme != 'https' or current.hostname != 'www.coolbet.com':
                raise BrowserAccessError('Coolbet-nettleseren ble omdirigert. Ingen priser hentet.')
            if response and response.status in (401, 403, 429):
                raise BrowserAccessError(f'Coolbet blokkerte bakgrunnsnettleseren (HTTP {response.status}).')
            if response and response.status >= 400:
                raise BrowserAccessError(f'Coolbet-siden svarte HTTP {response.status}.')
            if await self.page.locator('iframe[src*="_Incapsula_Resource"]').count():
                raise BrowserAccessError('Coolbet viser en tilgangskontroll i bakgrunnsnettleseren. Ingen priser hentet.')
        except BrowserAccessError:
            raise
        except Exception:
            # Playwright exception strings may contain browser logs, URLs or site text.
            raise BrowserAccessError('Coolbet-nettleseren kunne ikke startes eller åpne siden. '
                                     'Kontroller Playwright/Chromium-installasjonen og nettverkstilgangen.') from None

    async def _json(self, url, body=None):
        if not url.startswith(ORIGIN + '/') or urlsplit(self.page.url).hostname != 'www.coolbet.com':
            raise BrowserAccessError('Coolbet-nettleseren er ikke på forventet nettsted.')
        result = await self.page.evaluate(FETCH_JSON, {'url': url, 'body': body})
        status = result.get('status')
        if status != 200:
            raise BrowserAccessError(f'Coolbet avviste sportsdata i bakgrunnsnettleseren (HTTP {status}).')
        if not isinstance(result.get('data'), dict):
            raise BrowserAccessError('Coolbet ga en tilgangsside eller et ukjent datasvar i nettleseren.')
        return result['data']

    async def fetch(self):
        async with self.lock:
            try:
                async with asyncio.timeout(75):
                    await self._start()
                    observed_at = datetime.now(timezone.utc)
                    payload = await self._json(CATEGORY_URL + '?' + urlencode(PARAMS))
                    selected, skipped = select_markets(payload, observed_at)
                    prices = {}
                    for offset in range(0, len(selected), MAX_MARKETS_PER_REQUEST):
                        batch = selected[offset:offset + MAX_MARKETS_PER_REQUEST]
                        data = await self._json(ODDS_URL, {'marketIds': [[m['id']] for _, _, m in batch]})
                        if prices.keys() & data.keys():
                            raise ValueError('Overlapping price batches')
                        prices.update(data)
                    matches, skipped_prices = join_prices(selected, prices)
                    return matches, observed_at, skipped + skipped_prices
            except asyncio.CancelledError:
                await self._close()
                raise
            except BrowserAccessError:
                await self._close()
                raise
            except TimeoutError:
                await self._close()
                raise RuntimeError('Coolbet-nettleseren brukte for lang tid. Tidligere priser beholder opprinnelig utløpstid.') from None
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                await self._close()
                raise RuntimeError('Coolbet ga ufullstendige eller ukjente sportsdata. Tidligere priser er beholdt.') from None
            except Exception:
                await self._close()
                raise RuntimeError('Coolbet-nettleseren mistet forbindelsen. Ny oppstart forsøkes neste runde.') from None


collector = CoolbetBrowser()
