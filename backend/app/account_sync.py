"""Run with python -m app.account_sync; login stays in a private local browser."""
import argparse
import json
import os
import re
import threading
import time
from urllib.parse import urlsplit

from .accounts import ACCOUNTS, parse_amount, record_error, save_balance
from .config import DATA_DIR
from .database import database, initialize_database
from .providers.betinasia import save_session_token, token_from_websocket

ROOT = DATA_DIR / 'accounts'
SETUP_URLS = {'reddice': 'https://reddice.com/no/logg-inn'}

# Observed on the signed-in English Marathonbet account page, 2026-10-02.
# Read Available balance in the popup, never total balance or unsettled bets.
MARATHON_AVAILABLE_CONFIG = {
    'adapter': 'marathonbet_available_v1',
    'url': 'https://new.marathonbet.com/en/account/history/betting',
    'selector': '[data-test="balance-content"] [data-test="value--main"]',
    'authenticated_selector': '[data-test="desktop-profile"] [data-test="button--outline--secondary--logout"]',
    'currency_selector': '[data-test="appheader--desktopview"] [data-test="balance-amount"]',
    'currency': 'NOK', 'decimal': '.', 'group': ',',
}

BETINASIA_FUNDS_CONFIG = {
    'adapter': 'betinasia_funds_v1',
    'url': 'https://black.betinasia.com/trade/football/full-time',
    'selector': 'text=Funds',
    'authenticated_selector': 'text=Sign Out',
    'currency_selector': 'text=Funds',
    'currency': 'EUR', 'decimal': '.', 'group': ',',
}

POLYMARKET_CASH_CONFIG = {
    'adapter': 'polymarket_cash_v1',
    'url': 'https://polymarket.com/portfolio',
    'selector': 'role=link[name="Cash"]',
    'authenticated_selector': 'role=button[name="Open user menu"]',
    'currency_selector': 'role=link[name="Cash"]',
    'currency': 'USD', 'decimal': '.', 'group': ',',
}

BETWAY_CASH_CONFIG = {
    'adapter': 'betway_cash_v1',
    'url': 'https://betway.com/g/en/sports',
    'selector': '[data-testid="cash_balance"]',
    'authenticated_selector': '[data-testid="user-avatar"]',
    'currency_selector': '[data-testid="cash_balance"]',
    'currency': 'EUR', 'decimal': '.', 'group': ',',
}

NORSK_TIPPING_SALDO_CONFIG = {
    'adapter': 'norsk_tipping_saldo_v1',
    'url': 'https://www.norsk-tipping.no/sport/oddsen',
    'selector': 'section:has(> h3:text-is("Saldo")) p[aria-live="assertive"] span[aria-hidden="true"]',
    'authenticated_selector': 'role=button[name="Logg ut"]',
    'currency_selector': 'section:has(> h3:text-is("Saldo")) p[aria-live="assertive"] span.sr-only',
    'currency': 'NOK', 'decimal': ',', 'group': ' ',
}



def valid_url(account_id, url):
    parsed = urlsplit(url)
    host = ACCOUNTS[account_id]['host']
    return (parsed.scheme == 'https' and parsed.hostname is not None
            and (parsed.hostname == host or parsed.hostname.endswith('.' + host))
            and not parsed.username and not parsed.password and parsed.port in (None, 443))


class BalanceCheckError(ValueError):
    """Only fixed, non-sensitive diagnostics may be exposed to the frontend."""


def visible_field(page, selector):
    locator = page.locator(selector)
    locator.wait_for(state='visible', timeout=15000)
    if locator.count() != 1:
        raise ValueError('Kontrollfeltet må være entydig.')
    return locator


def explicit_currencies(text):
    text = text.upper()
    currencies = set(re.findall(r'(?<![A-Z])(?:EUR|USDC|USD|NOK|GBP|SEK|DKK)(?![A-Z])', text))
    if '€' in text:
        currencies.add('EUR')
    if '£' in text:
        currencies.add('GBP')
    return currencies


def parse_norsk_tipping_saldo(value, speech):
    speech = speech.replace('\xa0', ' ').replace('\u202f', ' ').strip()
    match = re.fullmatch(r'Saldo:\s*(\d+(?: \d{3})*) kroner og (\d{1,2})\s*øre', speech)
    if not match or not re.search(r'\bkr$', value):
        raise BalanceCheckError('Norsk Tipping: Kronevalutaen kunne ikke bekreftes.')
    try:
        amount = parse_amount(value, ',', ' ')
        spoken_amount = parse_amount(f'{match.group(1)},{int(match.group(2)):02d} kr', ',', ' ')
    except ValueError:
        raise BalanceCheckError('Norsk Tipping: Saldoen har ukjent tallformat.') from None
    if amount != spoken_amount:
        raise BalanceCheckError('Norsk Tipping: Synlig saldo og skjermlesertekst er ulike.')
    return amount


def parse_norsk_tipping_visible_saldo(text):
    """Read one NOK amount next to the Saldo heading when the markup changes."""
    text = text.replace('\xa0', ' ').replace('\u202f', ' ')
    values = re.findall(r'(?<![\d.,])\d[\d ]*,\d{2}\s*kr\b', text, flags=re.I)
    if len(values) != 1:
        raise BalanceCheckError('Norsk Tipping: Fant ikke én entydig krone-saldo ved Saldo-overskriften.')
    try:
        return parse_amount(values[0], ',', ' ')
    except ValueError:
        raise BalanceCheckError('Norsk Tipping: Synlig saldo har ukjent tallformat.') from None


def nearby_norsk_tipping_saldo(heading):
    for path in ('xpath=..', 'xpath=../..'):
        try:
            return parse_norsk_tipping_visible_saldo(heading.locator(path).inner_text())
        except Exception:
            continue
    raise BalanceCheckError('Norsk Tipping: Fant ikke saldo ved Saldo-overskriften.')


def check_session(page, account_id, config):
    if not valid_url(account_id, page.url):
        raise ValueError('Nettleseren er ikke på forventet nettsted.')
    if not config.get('authenticated_selector') or not config.get('currency_selector'):
        raise ValueError('Oppsettet mangler innloggings- og valutakontroll. Kjør setup på nytt.')
    # Configure an element exclusive to signed-in sessions, e.g. the logout button.
    try:
        visible_field(page, config['authenticated_selector'])
    except Exception:
        raise BalanceCheckError('Innloggingsfeltet mangler. Logg inn igjen på den engelske kontosiden.') from None
    try:
        text = visible_field(page, config['currency_selector']).inner_text().strip().upper()
    except Exception:
        raise BalanceCheckError('Valutafeltet kunne ikke leses på kontosiden.') from None
    currencies = explicit_currencies(text)
    # $ and kr alone are ambiguous and must not be guessed.
    if currencies != {config['currency']}:
        raise ValueError('Valuta kunne ikke bekreftes entydig på siden.')


def read_balance(page, account_id, config):
    if account_id == 'norsk_tipping' and config.get('adapter') == 'norsk_tipping_saldo_v1':
        if not valid_url(account_id, page.url):
            raise BalanceCheckError('Norsk Tipping: Uventet nettadresse.')
        heading = page.get_by_role('heading', name='Saldo', exact=True)
        if not heading.is_visible():
            try:
                profile = page.get_by_role('button', name='Profil', exact=True)
                profile.wait_for(state='visible', timeout=15000)
                if profile.count() != 1:
                    raise ValueError('Flere profilknapper.')
                profile.click()
                heading.wait_for(state='visible', timeout=10000)
            except Exception:
                raise BalanceCheckError('Norsk Tipping: Profilpanelet med Saldo ble ikke åpnet.') from None
        if heading.count() != 1:
            raise BalanceCheckError('Norsk Tipping: Saldo-overskriften er ikke entydig.')
        try:
            logout = page.get_by_role('button', name='Logg ut', exact=True)
            logout.wait_for(state='visible', timeout=10000)
            if logout.count() != 1:
                raise ValueError('Flere Logg ut-knapper.')
        except Exception:
            raise BalanceCheckError('Norsk Tipping: Innloggingen kunne ikke bekreftes.') from None
        section = page.locator('section:has(> h3:text-is("Saldo"))')
        visible = section.locator('p[aria-live="assertive"] span[aria-hidden="true"]')
        spoken = section.locator('p[aria-live="assertive"] span.sr-only')
        if section.count() == 1 and visible.count() == 1 and spoken.count() == 1:
            amount = parse_norsk_tipping_saldo(visible.inner_text().strip(), spoken.inner_text())
        else:
            try:
                amount = nearby_norsk_tipping_saldo(heading)
            except BalanceCheckError:
                reveal = section.locator('[data-track-id="profile-menu-show-balance"]')
                try:
                    reveal.wait_for(state='visible', timeout=15000)
                    if reveal.count() != 1:
                        raise ValueError('Flere vis-saldo-knapper.')
                    reveal.click()
                    amount = nearby_norsk_tipping_saldo(heading)
                except Exception:
                    raise BalanceCheckError('Norsk Tipping: Saldoen er verken synlig ved Saldo-overskriften eller tilgjengelig via Vis saldo.') from None
        if not logout.is_visible():
            raise BalanceCheckError('Norsk Tipping: Innloggingen utløp under saldolesingen.')
        return amount
    if account_id == 'betway' and config.get('adapter') == 'betway_cash_v1':
        if not valid_url(account_id, page.url):
            raise BalanceCheckError('Betway: Uventet nettadresse.')
        cash = page.locator(BETWAY_CASH_CONFIG['selector'])
        if not cash.is_visible():
            try:
                menu = visible_field(page, BETWAY_CASH_CONFIG['authenticated_selector'])
            except Exception:
                raise BalanceCheckError('Betway: Innlogget kontoknapp ble ikke synlig.') from None
            for _ in range(3):
                try:
                    menu.click(timeout=5000)
                    cash.wait_for(state='visible', timeout=5000)
                    break
                except Exception:
                    if cash.is_visible():
                        break
            else:
                raise BalanceCheckError('Betway: Kontovinduet med Cash ble ikke åpnet.')
        if visible_field(page, '[data-testid="cash"]').inner_text().strip() != 'Cash':
            raise BalanceCheckError('Betway: Fant ikke riktig Cash-rad.')
        check_session(page, account_id, config)
        value = visible_field(page, BETWAY_CASH_CONFIG['selector']).inner_text().strip()
        if explicit_currencies(value) != {'EUR'}:
            raise BalanceCheckError('Betway: Cash viser ikke euro.')
        try:
            amount = parse_amount(value, '.', ',')
        except ValueError:
            raise BalanceCheckError('Betway: Cash har ukjent tallformat.') from None
        check_session(page, account_id, config)
        return amount
    if account_id == 'polymarket' and config.get('adapter') == 'polymarket_cash_v1':
        if not valid_url(account_id, page.url):
            raise BalanceCheckError('Polymarket: Uventet nettadresse.')
        try:
            menu = page.get_by_role('button', name='Open user menu', exact=True)
            menu.wait_for(state='visible', timeout=15000)
        except Exception:
            raise BalanceCheckError('Polymarket: Innlogget kontomeny er ikke synlig.') from None
        cash = page.get_by_role('link', name=re.compile(r'^Cash\s+\$'))
        try:
            cash.wait_for(state='visible', timeout=15000)
        except Exception:
            raise BalanceCheckError('Polymarket: Cash-feltet er ikke synlig.') from None
        if cash.count() != 1:
            raise BalanceCheckError('Polymarket: Cash-feltet er ikke entydig.')
        match = re.fullmatch(r'Cash\s+(\$[\d,]+(?:\.\d{1,6})?)', cash.inner_text().strip())
        if not match:
            raise BalanceCheckError('Polymarket: Cash viser ikke ett dollarbeløp.')
        try:
            amount = parse_amount(match.group(1), '.', ',')
        except ValueError:
            raise BalanceCheckError('Polymarket: Cash har ukjent tallformat.') from None
        if not menu.is_visible():
            raise BalanceCheckError('Polymarket: Innloggingen ble ikke bekreftet etter saldolesing.')
        return amount
    if account_id == 'betinasia' and config.get('adapter') == 'betinasia_funds_v1':
        if not valid_url(account_id, page.url):
            raise BalanceCheckError('Nettleseren er ikke på BLACK.')
        # Opening the account menu only reveals a read-only breakdown.
        funds = page.locator('label').filter(has_text=re.compile(r'^funds$', re.I))
        if not funds.is_visible():
            account_name = config.get('account_name', '')
            if not account_name:
                raise BalanceCheckError('BLACK-oppsettet mangler kontonavn.')
            account_menu = page.get_by_text(account_name, exact=True)
            try:
                account_menu.wait_for(state='visible', timeout=15000)
            except Exception:
                raise BalanceCheckError('Kontomenyen i BLACK ble ikke lastet. Kontroller innloggingen.') from None
            if account_menu.count() != 1 or account_menu.inner_text().strip() != account_name:
                raise BalanceCheckError('Fant ikke en entydig kontomeny i BLACK.')
            for _ in range(3):
                try:
                    account_menu.click()
                    funds.wait_for(state='visible', timeout=5000)
                    break
                except Exception:
                    if funds.is_visible():
                        break
            if not funds.is_visible():
                raise BalanceCheckError('BLACK: Funds-raden ble ikke synlig etter åpning av kontomenyen.')
        if funds.count() != 1:
            raise BalanceCheckError('BLACK: Funds-etiketten finnes flere steder.')
        funds_row = funds.locator('..')
        funds_link = funds_row.get_by_role('link')
        if funds_link.count() != 1:
            raise BalanceCheckError('BLACK: Fant ikke ett entydig beløp ved Funds.')
        value = funds_link.inner_text().strip()
        # BLACK may render the € prefix as generated content: it appears in the
        # link's accessible name even when inner_text() contains only digits.
        euro_link = funds_row.get_by_role('link', name=re.compile(r'^\s*(?:€|EUR\b)'))
        if euro_link.count() != 1 or explicit_currencies(value) not in (set(), {'EUR'}):
            raise BalanceCheckError('BLACK: Funds-beløpet viser ikke euro.')
        try:
            amount = parse_amount(value, '.', ',')
        except ValueError:
            raise BalanceCheckError('BLACK: Funds-beløpet har ukjent tallformat.') from None
        if not funds.is_visible():
            raise BalanceCheckError('BLACK: Kontomenyen lukket før saldolesingen var ferdig.')
        return amount
    check_session(page, account_id, config)
    if account_id == 'marathonbet' and config.get('adapter') == 'marathonbet_available_v1':
        # This fixed read-only account control opens a breakdown; never click deposit/withdraw.
        balance = page.locator(MARATHON_AVAILABLE_CONFIG['selector'])
        if not balance.is_visible():
            button = page.get_by_role('button', name=re.compile(r'^Balance\s'))
            button.wait_for(state='visible', timeout=15000)
            if button.count() != 1:
                raise ValueError('Fant ikke en entydig knapp for saldooversikten.')
            button.click()
        label = visible_field(page, '[data-test="balance-content"] [data-test="title--main"]')
        if label.inner_text().strip() != 'Available balance':
            raise ValueError('Saldooversikten viser ikke forventet tilgjengelig saldo.')
        selector = MARATHON_AVAILABLE_CONFIG['selector']
    else:
        selector = config['selector']
    text = visible_field(page, selector).inner_text()
    currencies = explicit_currencies(text)
    if currencies and currencies != {config['currency']}:
        raise ValueError('Saldofeltet viser en annen valuta enn kontovalutaen.')
    amount = parse_amount(text, config['decimal'], config['group'])
    check_session(page, account_id, config)
    return amount


def wait_for_balance_after_login(page, account_id, config, stop_event, timeout=600):
    deadline = time.monotonic() + timeout
    last_error = None
    while True:
        try:
            return read_balance(page, account_id, config)
        except Exception as error:
            # Login pages and changed balance fields can both require recovery.
            last_error = str(error) if isinstance(error, BalanceCheckError) else None
            if stop_event.is_set() or time.monotonic() >= deadline:
                detail = f' Siste kontroll: {last_error}' if last_error else ''
                raise BalanceCheckError(f'Innlogging eller saldofelt ble ikke klart innen ti minutter.{detail}') from None
            page.wait_for_timeout(5000)


def sync(account_id, setup=False, inspect_errors=False, interactive_login=False,
         recovery_event=None, recovery_reason=None):
    from playwright.sync_api import sync_playwright
    folder = ROOT / account_id
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / 'config.json'
    config = None if setup else json.loads(path.read_text())
    stage = 'Nettleseren kunne ikke åpnes. Kontroller at oppsettsvinduet er stoppet.'
    with sync_playwright() as driver:
        launch_options = {'headless': False, 'accept_downloads': False}
        if account_id == 'reddice':
            browser = driver.webkit
        else:
            browser = driver.chromium
            launch_options['chromium_sandbox'] = True
        context = browser.launch_persistent_context(
            str(folder / 'profile'), **launch_options)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            black_tokens = []
            if account_id == 'betinasia':
                def capture_black_socket(socket):
                    token = token_from_websocket(socket.url)
                    if token:
                        black_tokens.append(token)
                page.on('websocket', capture_black_socket)
            url = config['url'] if config else SETUP_URLS.get(account_id, ACCOUNTS[account_id]['url'])
            if not valid_url(account_id, url):
                raise ValueError('Ugyldig konto-URL.')
            stage = 'Kontosiden kunne ikke lastes. Kontroller nettverk og tilgang til nettstedet.'
            page.goto(url, wait_until='commit' if setup else 'domcontentloaded', timeout=45000)
            if interactive_login:
                input('Logg inn i nettleservinduet om nødvendig. Trykk Enter når kontosiden er klar: ')
            if setup:
                input('Logg inn selv i nettleseren og åpne tilgjengelig saldo. Trykk Enter her når klart: ')
                if not valid_url(account_id, page.url):
                    raise ValueError('Åpne bookmakerens eget nettsted før du fortsetter.')
                selector = input('CSS-selektor for kun beløpet (Inspiser → Copy selector): ').strip()
                authenticated_selector = input('CSS-selektor for et synlig felt som bare finnes innlogget (f.eks. Logg ut): ').strip()
                currency_selector = input('CSS-selektor for valuta (må vise valutakode, € eller £): ').strip()
                currency = input('Valuta som faktisk vises (EUR/USD/NOK/GBP/SEK/DKK/USDC): ').strip().upper()
                decimal = input('Desimaltegn (. eller ,): ').strip()
                group = input('Tusenskille (. / , / space / none): ').strip()
                group = {'space': ' ', 'none': ''}.get(group, group)
                # Never persist auth codes or tokens embedded in the current URL.
                url = input('Stabil HTTPS-adresse til saldosiden uten token/query (Enter = startsiden): ').strip() or ACCOUNTS[account_id]['url']
                if not valid_url(account_id, url) or urlsplit(url).query or urlsplit(url).fragment:
                    raise ValueError('Bruk en stabil adresse uten query eller fragment.')
                if currency not in {'EUR', 'USD', 'NOK', 'GBP', 'SEK', 'DKK', 'USDC'}:
                    raise ValueError('Valuta støttes ikke.')
                config = {'url': url, 'selector': selector, 'currency': currency, 'decimal': decimal, 'group': group,
                          'authenticated_selector': authenticated_selector, 'currency_selector': currency_selector}
                amount = read_balance(page, account_id, config)
                if input(f'Lest {amount} {currency}. Er dette tilgjengelig saldo, uten bonus/åpne posisjoner? Skriv JA: ').strip() != 'JA':
                    raise ValueError('Oppsett avbrutt uten lagring.')
                # Confirm the selector also works after opening the saved URL.
                page.goto(url, wait_until='domcontentloaded', timeout=45000)
                amount = read_balance(page, account_id, config)
                path.write_text(json.dumps(config, indent=2))
                path.chmod(0o600)
            else:
                stage = 'Saldooversikten kunne ikke leses. Kontroller at Balance-knappen og Available balance vises.'
                if recovery_event is None:
                    amount = read_balance(page, account_id, config)
                else:
                    reason = f' {recovery_reason}' if recovery_reason else ''
                    print(f"{ACCOUNTS[account_id]['name']}: Saldokontroll feilet.{reason} "
                          'Kontroller konto- og saldovisningen i det åpne nettleservinduet. '
                          'Leser på nytt automatisk.', flush=True)
                    amount = wait_for_balance_after_login(page, account_id, config, recovery_event)
            if account_id == 'betinasia' and black_tokens:
                save_session_token(black_tokens[-1])
            save_balance(account_id, amount, config['currency'], 'browser', checks_passed=True)
            print(f"{ACCOUNTS[account_id]['name']}: {amount} {config['currency']} lagret. Innloggingsfelt, valuta og beløpsformat kontrollert.")
            if account_id == 'betinasia':
                if black_tokens:
                    print('BLACK: Odds-token fra Chromium er oppdatert lokalt.', flush=True)
                else:
                    print('BLACK: Ingen ny odds-token ble observert i Chromium. Tidligere token er beholdt.', flush=True)
        except BalanceCheckError as error:
            if inspect_errors:
                print(str(error), flush=True)
                input('Nettleseren står åpen for feilsøking. Gi beskjed i chatten. Enter lukker vinduet: ')
            raise
        except Exception:
            if inspect_errors:
                print(stage, flush=True)
                input('Nettleseren står åpen for feilsøking. Gi beskjed i chatten. Enter lukker vinduet: ')
            raise BalanceCheckError(stage) from None
        finally:
            context.close()


def recover_account(account_id, stop_event, reason=None):
    """Keep one expired account's browser open without delaying the other accounts."""
    import fcntl
    folder = ROOT / account_id
    with (folder / '.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if stop_event.is_set():
            return
        try:
            sync(account_id, recovery_event=stop_event, recovery_reason=reason)
            print(f"{ACCOUNTS[account_id]['name']}: Innlogging og saldoavlesning gjenopprettet.", flush=True)
        except BalanceCheckError as error:
            record_error(account_id, str(error))
            print(f'{account_id}: {error}', flush=True)
        except Exception:
            record_error(account_id)
            print(f'{account_id}: Kunne ikke gjenoppta saldolesing.', flush=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['setup', 'sync', 'manual', 'disconnect'])
    parser.add_argument('account', choices=[*ACCOUNTS, 'all'])
    parser.add_argument('--additional', nargs='*', choices=list(ACCOUNTS), default=[],
                        help='Flere kontoer ved sync; nyttig når bare et utvalg er tilkoblet')
    parser.add_argument('--amount', help='Manuell saldo uten tusenskille, punktum som desimaltegn')
    parser.add_argument('--currency', choices=['EUR', 'USD', 'NOK', 'GBP', 'SEK', 'DKK', 'USDC'])
    parser.add_argument('--inspect-errors', action='store_true', help='Behold nettleseren åpen ved lesefeil')
    parser.add_argument('--login', action='store_true', help='Vent på manuell innlogging i lagret nettleserprofil før synkronisering')
    parser.add_argument('--watch', action='store_true', help='Gjenta synkronisering hvert 5. minutt')
    args = parser.parse_args()
    if args.login and (args.action != 'sync' or args.account == 'all' or args.additional or args.watch):
        parser.error('--login krever sync av én konto uten --watch')
    if args.watch and args.action != 'sync':
        parser.error('--watch gjelder bare sync')
    if args.action == 'manual' and (args.account == 'all' or args.amount is None or not args.currency):
        parser.error('manual krever én konto, --amount og --currency')
    if args.additional and (args.action != 'sync' or args.account == 'all'):
        parser.error('--additional krever sync og én startkonto')
    initialize_database()
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    ROOT.chmod(0o700)
    # Each account owns its browser profile independently. Marathonbet can keep
    # updating while another account is being configured.
    import fcntl
    ids = list(ACCOUNTS) if args.account == 'all' else list(dict.fromkeys([args.account, *args.additional]))
    stop_event = threading.Event()
    recoveries = {}
    while not stop_event.is_set():
        failed = False
        for account_id in ids:
            if account_id in recoveries and recoveries[account_id].is_alive():
                continue
            recoveries.pop(account_id, None)
            recovery_needed = False
            recovery_reason = None
            folder = ROOT / account_id
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            with (folder / '.lock').open('w') as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    print(f'{account_id}: en annen prosess bruker denne kontoen.', flush=True)
                    failed = True
                    continue
                try:
                    if args.action == 'manual':
                        save_balance(account_id, args.amount, args.currency, 'manual')
                        print('Manuell saldo lagret.')
                    elif args.action == 'disconnect':
                        import shutil
                        folder = ROOT / account_id
                        if folder.exists():
                            shutil.rmtree(folder)
                        with database() as connection:
                            connection.execute('DELETE FROM account_balances WHERE account_id=?', (account_id,))
                        print(f'{account_id}: lokal profil og saldo slettet.')
                    else:
                        if args.action == 'sync' and not (ROOT / account_id / 'config.json').exists():
                            print(f'{account_id}: ikke satt opp; kjør setup {account_id}.')
                            failed = True
                            continue
                        sync(account_id, setup=args.action == 'setup', inspect_errors=args.inspect_errors,
                             interactive_login=args.login)
                except BalanceCheckError as error:
                    record_error(account_id, str(error))
                    print(f'{account_id}: {error}', flush=True)
                    failed = True
                    recovery_needed = args.watch and args.action == 'sync'
                    recovery_reason = str(error)
                except Exception:
                    # Provider exceptions can contain private page text, URLs or cookies.
                    record_error(account_id)
                    print(f'{account_id}: kunne ikke lese saldo. Kontroller innlogging, valuta og selektor med setup {account_id}.')
                    failed = True
            if recovery_needed:
                worker = threading.Thread(target=recover_account,
                                          args=(account_id, stop_event, recovery_reason), daemon=True)
                recoveries[account_id] = worker
                worker.start()
        if not args.watch:
            if failed:
                raise SystemExit(1)
            break
        print('Neste runde om 5 minutter. Ctrl+C stopper.')
        time.sleep(300)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nSaldosynkronisering stoppet.')
