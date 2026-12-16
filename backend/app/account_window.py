"""User-requested account checks in dedicated browser profiles. Never submit wagers."""
import asyncio
import os
import re

from .account_sync import (BETWAY_CASH_CONFIG, MARATHON_AVAILABLE_CONFIG, NORSK_TIPPING_SALDO_CONFIG,
                           POLYMARKET_CASH_CONFIG, parse_norsk_tipping_saldo, valid_url)
from .accounts import parse_amount
from .config import DATA_DIR


WEB = {'betway': BETWAY_CASH_CONFIG,
       'norsk_tipping': NORSK_TIPPING_SALDO_CONFIG,
       'marathonbet': MARATHON_AVAILABLE_CONFIG,
       'polymarket': POLYMARKET_CASH_CONFIG,
       'reddice': {'url': 'https://reddice.com/no/logg-inn'}}


async def visible(item):
    return await item.count() == 1 and await item.is_visible()


async def inspect_account(key, page, config):
    if not valid_url(key, page.url):
        return None
    if key == 'betway':
        menu = page.locator(config['authenticated_selector'])
        cash = page.locator(config['selector'])
        if not await visible(menu):
            return None
        if not await visible(cash):
            await menu.click(timeout=1500)
            await cash.wait_for(state='visible', timeout=4000)
        label = page.locator('[data-testid="cash"]')
        if await visible(label) and (await label.inner_text()).strip() == 'Cash' and await visible(cash):
            value = (await cash.inner_text()).strip()
            if re.fullmatch(r'(?:EUR|€)\s*[0-9,.]+|[0-9,.]+\s*(?:EUR|€)', value):
                return parse_amount(value), 'EUR'
        return (None, None)
    if key == 'reddice':
        # Accept only a unique, explicitly labelled balance with currency.
        logout = page.get_by_text(re.compile(r'^(Logg ut|Log out|Sign out)$', re.I))
        if await visible(logout):
            label = page.get_by_text(re.compile(
                r'^(?:Tilgjengelig saldo|Available balance|Saldo|Balance)\s*:?\s*(?:EUR|NOK|€)?\s*[0-9., ]+\s*(?:EUR|NOK|€)?$', re.I))
            if await visible(label):
                value = re.sub(r'^(?:Tilgjengelig saldo|Available balance|Saldo|Balance)\s*:?\s*', '',
                               (await label.inner_text()).strip(), flags=re.I)
                currency = re.findall(r'EUR|NOK|€', value)
                if len(currency) == 1 and re.fullmatch(r'(?:EUR|NOK|€)?\s*\d+(?:[.,]\d{2})?\s*(?:EUR|NOK|€)?', value):
                    return parse_amount(value.replace(',', '.')), 'EUR' if currency[0]=='€' else currency[0]
            return (None, None)
        return None
    if key == 'norsk_tipping':
        logout = page.get_by_role('button', name='Logg ut', exact=True)
        profile = page.get_by_role('button', name='Profil', exact=True)
        if not await visible(logout):
            if await visible(profile) and not await visible(page.get_by_role('heading', name='Saldo')):
                await profile.click(timeout=1200)
            return None
        amount, speech = page.locator(config['selector']), page.locator(config['currency_selector'])
        if await visible(amount) and await speech.count() == 1:
            return (parse_norsk_tipping_saldo((await amount.inner_text()).strip(), await speech.inner_text()),'NOK')
        return (None, None)
    if not await visible(page.locator(config['authenticated_selector'])):
        return None
    amount = (page.get_by_role('link', name=re.compile(r'^Cash\s+\$')) if key == 'polymarket'
              else page.locator(config['selector']))
    if key == 'marathonbet' and not await visible(amount):
        button = page.get_by_role('button', name=re.compile(r'^Balance\s'))
        if await visible(button):
            await button.click(timeout=1500)
            await amount.wait_for(state='visible', timeout=4000)
    if not await visible(amount):
        return (None, None)
    text = (await amount.inner_text()).strip()
    if key == 'polymarket':
        match = re.fullmatch(r'Cash\s*\$([0-9,.]+)', text)
        return (parse_amount(match[1]), 'USD') if match else (None, None)
    if key == 'marathonbet':
        label = page.locator('[data-test="balance-content"] [data-test="title--main"]')
        if not await visible(label) or (await label.inner_text()).strip() != 'Available balance':
            return (None, None)
        currency = re.findall(r'\b(?:NOK|EUR|USD|GBP|SEK|DKK)\b|€', text)
        if len(currency) == 1:
            return parse_amount(text), 'EUR' if currency[0] == '€' else currency[0]
        return (None, None)


class AccountWindowError(RuntimeError):
    """Only fixed diagnostics suitable for the account status."""


def navigation_error(exc):
    # Playwright exceptions can include full redirect URLs and session parameters.
    message = str(exc).splitlines()[0] if str(exc) else ''
    for code in ('ERR_HTTP2_PROTOCOL_ERROR', 'ERR_CONNECTION_RESET', 'ERR_CONNECTION_CLOSED',
                 'ERR_CONNECTION_REFUSED', 'ERR_NAME_NOT_RESOLVED', 'ERR_TIMED_OUT',
                 'ERR_ABORTED', 'ERR_SSL_PROTOCOL_ERROR', 'ERR_CERT_AUTHORITY_INVALID'):
        if code in message:
            return code
    if 'timeout' in message.lower():
        return 'tidsavbrudd'
    if 'cancelled' in message.lower() or 'interrupted' in message.lower():
        return 'avbrutt sidelasting'
    if 'secure connection' in message.lower() or 'certificate' in message.lower():
        return 'feil ved sikker tilkobling'
    for fragment, description in (
        ('cannot find host', 'fant ikke servernavnet'),
        ('hostname could not be found', 'fant ikke servernavnet'),
        ('could not connect to the server', 'fikk ikke kontakt med serveren'),
        ('network connection was lost', 'nettverksforbindelsen ble brutt'),
        ('internet connection appears to be offline', 'ingen nettforbindelse'),
        ('frame load interrupted', 'avbrutt sidelasting'),
        ('internal error', 'intern nettleserfeil'),
    ):
        if fragment in message.lower():
            return description
    return 'sidelasting mislyktes'


async def check(key, *, on_status=None):
    from playwright.async_api import Error, async_playwright
    config = WEB[key]
    root = DATA_DIR / 'accounts' / key
    async with async_playwright() as driver:
        context = None
        browser_name = 'WebKit'
        if key == 'reddice' and os.path.isfile(driver.webkit.executable_path):
            folder = root / 'profile-webkit'
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                context = await driver.webkit.launch_persistent_context(
                    str(folder), headless=False, accept_downloads=False)
            except Error:
                # Only fall back on launch failure, never after an HTTP refusal.
                if on_status:
                    on_status('WebKit startet ikke. Åpner kontovinduet i Chromium eller Chrome.')
        if context is None:
            browser_name = 'Chromium'
            folder = root / 'profile'
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            options = dict(headless=False, accept_downloads=False, chromium_sandbox=True)
            if not os.path.isfile(driver.chromium.executable_path):
                options['channel'] = 'chrome'
                browser_name = 'Chrome'
            try:
                context = await driver.chromium.launch_persistent_context(str(folder), **options)
            except Error as exc:
                raise AccountWindowError('Kontovinduet kunne ikke starte. Sjekk om profilen allerede er åpen.') from exc
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            page.set_default_timeout(1800)
            failure = None
            main_error = None

            def failed_request(request):
                nonlocal main_error
                try:
                    if request.is_navigation_request() and request.frame == page.main_frame:
                        main_error = navigation_error(request.failure or '')
                except Error:
                    return  # A failed navigation can have no associated frame.

            if key == 'reddice':
                page.on('requestfailed', failed_request)
            try:
                response = await page.goto(config['url'], wait_until='commit', timeout=30000)
            except Error as exc:
                if page.is_closed():
                    return None
                if key != 'reddice':
                    raise AccountWindowError('Kunne ikke laste kontosiden. Sjekk om den åpnes i vanlig nettleser.') from exc
                reason = navigation_error(exc)
                if reason == 'sidelasting mislyktes' and main_error:
                    reason = main_error
                failure = f'RedDice i {browser_name} ({reason}).'
                if on_status:
                    on_status(f'{failure} Venter på eventuell videresending …')
            else:
                if response and response.status >= 400:
                    raise AccountWindowError(f'Kontosiden svarte HTTP {response.status}. Ingen saldo hentet.')
            if key == 'reddice' and page.url == 'about:blank' and not page.is_closed():
                try:
                    await page.wait_for_url(lambda url: url != 'about:blank', wait_until='commit', timeout=4000)
                except Error:
                    if page.url == 'about:blank':
                        raise AccountWindowError(
                            f'{failure or browser_name} Kontovinduet ble stående på about:blank. '
                            'Velg «Åpne i Safari» for manuell kontroll.') from None
            if failure and on_status:
                on_status(f'{failure} Hvis siden ikke vises, velg «Åpne i Safari».')
            confirmed = None
            hint_at = float('inf') if failure else asyncio.get_running_loop().time() + 20
            async with asyncio.timeout(600):
                while not page.is_closed():
                    try:
                        result = await inspect_account(key, page, config)
                        if key == 'reddice' and result == (None, None) and valid_url(key, page.url):
                            confirmed = result
                            if on_status:
                                on_status('Innlogging bekreftet. Åpne kontomenyen for å vise saldo, eller lukk vinduet.')
                                on_status = None
                        elif result and valid_url(key, page.url):
                            return result
                    except Exception:
                        # A redirect during login can invalidate a locator.
                        pass
                    if key == 'reddice' and on_status and asyncio.get_running_loop().time() >= hint_at:
                        on_status('Venter på RedDice. Åpne kontomenyen etter innlogging. Hvis bare logoen vises, lukk vinduet og sjekk siden i Safari.')
                        hint_at = float("inf")
                    await asyncio.sleep(2)
                if failure and confirmed is None:
                    raise AccountWindowError(f'{failure} Ingen saldo hentet.')
                return confirmed
        finally:
            await context.close()
