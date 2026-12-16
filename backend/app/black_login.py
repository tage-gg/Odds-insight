"""Interactive, one-shot BLACK login. Load Playwright only for a login."""
import asyncio
import json
import os
import re
from urllib.parse import urlsplit

from .accounts import parse_amount
from .config import DATA_DIR
from .providers.betinasia import URL, save_session_token, token_from_websocket


def black_page(page):
    try:
        url = urlsplit(page.url)
        return (url.scheme == 'https' and url.hostname == 'black.betinasia.com'
                and url.port in (None, 443) and not url.username and not url.password)
    except ValueError:
        return False


def observe_login(page, result):
    """Accept only BLACK's own non-demo price stream after its sync acknowledgement."""
    def opened(socket):
        if result.done() or not black_page(page):
            return
        token = token_from_websocket(socket.url)
        if not token:
            return

        def received(frame):
            if result.done() or not black_page(page):
                return
            try:
                messages = json.loads(frame)
            except (ValueError, TypeError):
                return
            if not isinstance(messages, list) or not messages:
                return
            if any(not isinstance(m, list) or not m or m[0] == 'error' for m in messages):
                socket.remove_listener('framereceived', received)
                return
            if any(m[0] == 'synced' for m in messages):
                result.set_result((token, page))

        socket.on('framereceived', received)

    page.on('websocket', opened)


class BrowserUnavailable(RuntimeError):
    pass


async def read_funds(page):
    """Read an unambiguous EUR Funds label in the existing signed-in window."""
    if not black_page(page):
        return None
    funds = page.locator('label').filter(has_text=re.compile(r'^funds$', re.I))
    if not await funds.is_visible():
        config = DATA_DIR / 'accounts' / 'betinasia' / 'config.json'
        name = json.loads(config.read_text()).get('account_name')
        if not name or not isinstance(name, str):
            return None
        menu = page.get_by_text(name, exact=True)
        await menu.wait_for(state='visible', timeout=3000)
        if await menu.count() != 1 or not black_page(page):
            return None
        await menu.click(timeout=1500)
        await funds.wait_for(state='visible', timeout=1500)
    row = funds.locator('..')
    link = row.get_by_role('link', name=re.compile(r'^\s*(?:€|EUR\b)'))
    if await row.get_by_role('link').count() != 1 or await link.count() != 1:
        return None
    text = (await link.inner_text(timeout=1000)).strip()
    if (black_page(page) and await funds.is_visible()
            and re.fullmatch(r'(?:(?:€|EUR)\s*)?[0-9,.]+', text)):
        return parse_amount(text, '.', ',')
    return None


async def login(on_funds=None):
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise BrowserUnavailable() from None

    async with async_playwright() as driver:
        options = {'headless': False, 'chromium_sandbox': True}
        try:
            if not os.path.isfile(driver.chromium.executable_path):
                raise FileNotFoundError()
            browser = await driver.chromium.launch(**options)
        except Exception:
            try:
                browser = await driver.chromium.launch(channel='chrome', **options)
            except Exception:
                raise BrowserUnavailable() from None
        try:
            context = await browser.new_context(accept_downloads=False)
            result = asyncio.get_running_loop().create_future()
            context.on('page', lambda page: observe_login(page, result))
            page = await context.new_page()
            print('Logg inn selv i BLACK-vinduet og åpne fotballodds. Vinduet lukkes ved synkronisering.', flush=True)
            await page.goto(URL, wait_until='commit', timeout=45000)
            async with asyncio.timeout(600):
                while not result.done():
                    if not browser.is_connected() or not context.pages:
                        print('Innlogging avbrutt. Tidligere sesjon er beholdt.')
                        return False
                    await asyncio.wait([result], timeout=1)
                token, signed_in_page = result.result()
                save_session_token(token)
                if on_funds:
                    try:
                        amount = await asyncio.wait_for(read_funds(signed_in_page), timeout=6)
                    except Exception:
                        # Missing Funds must never invalidate an authenticated price stream.
                        amount = None
                    if amount is not None:
                        on_funds(amount)
                print('BLACK-sesjonen er lagret lokalt. Backend bruker den ved neste henting.', flush=True)
                return True
        finally:
            await browser.close()


if __name__ == '__main__':
    try:
        success = asyncio.run(login())
    except (KeyboardInterrupt, TimeoutError):
        print('Innlogging avbrutt eller tidsfristen utløpt. Prøv igjen.')
        success = False
    except Exception:
        # Browser diagnostics may contain session URLs.
        print('Kunne ikke fullføre BLACK-innloggingen. Sjekk nettverk og Chrome-installasjon.')
        success = False
    raise SystemExit(0 if success else 1)
