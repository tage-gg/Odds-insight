"""Conservative browser order adapter for the user's own Marathonbet account.

No browser fingerprint changes, proxies, CAPTCHA handling or automatic retries.
An uncertain submission is reported as unknown and must be reconciled manually.
"""
import fcntl
import json
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from urllib.parse import urljoin

from .account_sync import BalanceCheckError, MARATHON_AVAILABLE_CONFIG, ROOT, read_balance
from .bookmakers import safe_link
from .team_names import team_key


@dataclass(frozen=True)
class Placement:
    status: str
    detail: str


class CouponCheckError(ValueError):
    """A fixed, non-sensitive reason that can be shown in the activity log."""


def diagnostic_hold_seconds():
    """Give the owner time to photograph a failed pre-submission coupon."""
    try:
        return max(0, min(300, int(os.getenv('MARATHONBET_BOT_DIAGNOSTIC_HOLD_SECONDS', '120'))))
    except ValueError:
        return 120


def hold_failed_coupon(cancel_event=None):
    seconds = diagnostic_hold_seconds()
    if seconds:
        if cancel_event is None:
            time.sleep(seconds)
        else:
            cancel_event.wait(seconds)


def parse_minimum(label, currency):
    match = re.fullmatch(r'Amount, min (\d+(?:\.\d{1,2})?) ([A-Z]{3})', label.strip())
    if not match or match[2] != currency:
        raise ValueError('Minsteinnsats kunne ikke bekreftes i kupongen.')
    return Decimal(match[1])


def coupon_minimum(amount, currency):
    values = set()
    for attribute in ('placeholder', 'aria-label'):
        label = amount.get_attribute(attribute) or ''
        try:
            values.add(parse_minimum(label, currency))
        except ValueError:
            continue
    if len(values) != 1:
        raise CouponCheckError('Minsteinnsatsen kunne ikke bekreftes i innsatsfeltet.')
    return values.pop()


def parse_price(label, outcome):
    match = re.fullmatch(rf'{re.escape(outcome)}\s+(\d+(?:\.\d+)?)', label.strip())
    if not match:
        raise ValueError('Odds og utfall kunne ikke bekreftes på kampsiden.')
    return Decimal(match[1])


def fixture_names_from_title(title, home, away):
    """Confirm both sides and their order using the shared, explicit team aliases."""
    match = re.match(r'^(.+?) vs (.+?) on \d{1,2}\.\d{1,2}\.\d{4} \(', title)
    if not match or team_key(match[1]) != team_key(home) or team_key(match[2]) != team_key(away):
        return None
    return match[1], match[2]


def coupon_link_matches(label, href, event_url, team, outcome):
    """Require the selected result and the exact event, allowing display aliases."""
    if not href or safe_link('marathonbet', urljoin(event_url, href)) != event_url:
        return False
    label = re.sub(r'\s+', ' ', label).strip()
    if outcome == 'X':
        return bool(re.match(r'^Match Result: Draw(?:\s|$)', label))
    match = re.match(r'^Match Result: (.+?) to Win(?:\s|$)', label)
    return bool(match and team_key(match[1]) == team_key(team))


def coupon_selection_label(slip):
    """Read the same label used to locate the selection by accessible name.

    The event link's visible text can contain only the fixture names, while
    its accessible label also identifies the market and selected outcome.
    """
    # Playwright's role locator uses the computed accessible name, which can
    # include labels on descendants that are absent from innerText and from
    # the link's own aria-label/aria-labelledby attributes.
    snapshot = slip.aria_snapshot()
    match = re.search(r'\blink "([^"]+)"', snapshot.splitlines()[0])
    if match:
        return match[1]
    return slip.evaluate('''element => {
        const ids = (element.getAttribute('aria-labelledby') || '').trim();
        if (ids) {
            const labels = ids.split(/\\s+/).map(id => document.getElementById(id))
                .filter(Boolean).map(node => node.textContent.trim()).filter(Boolean);
            if (labels.length) return labels.join(' ');
        }
        return element.getAttribute('aria-label') || element.innerText;
    }''')


def available_balance(context, config, currency):
    """Read available funds on the account page in the order's browser session."""
    if config.get('currency') != currency:
        raise BalanceCheckError('Kontovalutaen stemmer ikke med ordrevalutaen.')
    try:
        account_page = context.new_page()
        try:
            account_page.goto(MARATHON_AVAILABLE_CONFIG['url'], wait_until='domcontentloaded', timeout=45000)
            return Decimal(read_balance(account_page, 'marathonbet', config))
        finally:
            account_page.close()
    except Exception:
        raise BalanceCheckError('Tilgjengelig saldo kunne ikke verifiseres på Marathonbets kontoside.') from None


@contextmanager
def account_lock():
    folder = ROOT / 'marathonbet'
    lock_path = folder / '.lock'
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Marathonbet-profilen brukes av saldosynkroniseringen.') from None
        yield folder


def _submit_single(*, event_url, home, away, selection, expected_odds, stake, currency,
                   cancel_event=None, phase):
    """One submission attempt; never call twice for the same provider event ID."""
    if safe_link('marathonbet', event_url) != event_url or '/betting/event/' not in event_url:
        raise ValueError('Ugyldig Marathonbet-kamplenke.')
    if currency not in {'NOK', 'EUR'} or stake <= 0 or expected_odds <= 1:
        raise ValueError('Ugyldig ordrebeløp eller odds.')
    outcome = '1' if selection == f'{home} to win' else '2' if selection == f'{away} to win' else 'X' if selection == 'Draw' else None
    if outcome is None:
        raise ValueError('Kun fulltid 1X2 støttes.')

    from playwright.sync_api import expect, sync_playwright
    phase[0] = 'profil og nettleser'
    with account_lock() as folder:
        config = json.loads((folder / 'config.json').read_text())
        if config.get('adapter') != MARATHON_AVAILABLE_CONFIG['adapter'] or config.get('currency') != currency:
            raise ValueError('Marathonbet-profil og ordrevaluta stemmer ikke.')
        with sync_playwright() as driver:
            context = driver.chromium.launch_persistent_context(
                str(folder / 'profile'), headless=False, accept_downloads=False,
                chromium_sandbox=True)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                phase[0] = 'kampside'
                page.goto(event_url, wait_until='domcontentloaded', timeout=45000)
                phase[0] = 'innlogging og saldo'
                if available_balance(context, config, currency) < stake:
                    return Placement('skipped', 'Tilgjengelig saldo på kontosiden er lavere enn innsatsen.')
                phase[0] = 'kampnavn'
                displayed_names = fixture_names_from_title(page.title(), home, away)
                if displayed_names is None:
                    return Placement('skipped', 'Kampnavnene stemmer ikke med Marathonbet-siden. Ingen kupong ble åpnet.')
                displayed_home, displayed_away = displayed_names
                team = displayed_home if outcome == '1' else displayed_away if outcome == '2' else 'Draw'

                # Exactly one full-time 1X2 button must have the target side and
                # a price at least as good as the fresh public quote.
                phase[0] = 'oddsvalg'
                candidates = page.get_by_role('button', name=re.compile(rf'^{re.escape(outcome)}\s+\d+(?:\.\d+)?$'))
                if candidates.count() != 1:
                    raise ValueError('Fulltid 1X2-utvalget er ikke entydig.')
                current_odds = parse_price(candidates.inner_text(), outcome)
                if current_odds != expected_odds:
                    return Placement('skipped', 'Oddsen på kampsiden avviker fra full Kelly-beregningen.')
                if cancel_event is not None and cancel_event.is_set():
                    return Placement('skipped', 'Overvåkingen ble stoppet før kupongen ble åpnet.')
                phase[0] = 'oddsklikk'
                candidates.click()

                phase[0] = 'kupongens kamp og utfall'
                slips = page.get_by_role('link', name=re.compile(r'^Match Result:'))
                try:
                    slips.first.wait_for(state='visible', timeout=30000)
                except Exception:
                    raise CouponCheckError('Kupongen ble ikke synlig innen tretti sekunder.') from None
                try:
                    expect(slips).to_have_count(1, timeout=10000)
                except Exception:
                    if slips.count() > 1:
                        raise CouponCheckError('Kupongen inneholder flere valg. Tøm den før neste forsøk.') from None
                    raise CouponCheckError('Kupongvalget forsvant før kontrollen var ferdig.') from None
                slip = slips.first
                if not coupon_link_matches(coupon_selection_label(slip), slip.get_attribute('href'),
                                           event_url, team, outcome):
                    raise CouponCheckError('Kupongen bekrefter ikke riktig kamp og utfall.')
                phase[0] = 'kupongens odds'
                numeric_buttons = page.get_by_role('button', name=re.compile(r'^\d+(?:\.\d+)?$')).all()
                slip_prices = [item for item in numeric_buttons
                               if Decimal(item.inner_text().strip()) == expected_odds]
                if len(slip_prices) != 1:
                    raise CouponCheckError('Kupongens odds stemmer ikke entydig med beregningen.')
                phase[0] = 'kupongens innsatsfelt'
                # Chromium may expose numeric inputs as spinbuttons rather than
                # textboxes. Match the actual input, then verify its minimum.
                amount = page.locator('input[placeholder^="Amount, min "], input[aria-label^="Amount, min "]')
                try:
                    amount.wait_for(state='visible', timeout=10000)
                except Exception:
                    raise CouponCheckError('Kupongens innsatsfelt ble ikke synlig innen ti sekunder.') from None
                if amount.count() != 1:
                    raise CouponCheckError('Kupongens innsatsfelt er ikke entydig.')
                phase[0] = 'kupongens minsteinnsats'
                minimum = coupon_minimum(amount, currency)
                if stake < minimum:
                    return Placement('skipped', f'Full Kelly {stake} {currency} er under kupongens minimum {minimum} {currency}.')
                phase[0] = 'innsats i kupongen'
                amount.fill(f'{stake:.2f}')
                phase[0] = 'innsendingskontroll'
                button = page.get_by_role('button', name=re.compile(r'^Place Bet(?:\s|$)', re.I))
                try:
                    button.first.wait_for(state='visible', timeout=10000)
                except Exception:
                    raise CouponCheckError('Kupongens innsendingknapp ble ikke synlig innen ti sekunder.') from None
                if button.count() != 1:
                    raise CouponCheckError('Kupongen viser ikke én entydig innsendingknapp.')
                try:
                    expect(button).to_be_enabled(timeout=10000)
                except Exception:
                    raise CouponCheckError('Innsendingknappen ble ikke aktiv etter at innsatsen ble fylt inn.') from None
                # Re-read every field immediately before the irreversible click.
                if (slip.count() != 1 or not slip_prices[0].is_visible()
                        or Decimal(slip_prices[0].inner_text().strip()) != expected_odds
                        or amount.input_value() != f'{stake:.2f}'):
                    raise CouponCheckError('Kupongen endret seg før innsending.')
                if cancel_event is not None and cancel_event.is_set():
                    return Placement('skipped', 'Overvåkingen ble stoppet før innsending.')
                phase[0] = 'saldo før innsending'
                available = available_balance(context, config, currency)
                if available < stake:
                    return Placement('skipped', 'Tilgjengelig saldo på kontosiden er lavere enn innsatsen.')
                if cancel_event is not None and cancel_event.is_set():
                    return Placement('skipped', 'Overvåkingen ble stoppet før innsending.')
                if (slip.count() != 1 or not slip_prices[0].is_visible()
                        or Decimal(slip_prices[0].inner_text().strip()) != expected_odds
                        or amount.input_value() != f'{stake:.2f}' or not button.is_enabled()):
                    raise CouponCheckError('Kupongen endret seg etter siste saldokontroll.')
                phase[0] = 'innsending'
                button.click()
                phase[0] = 'bekreftelse'
                try:
                    page.get_by_text(re.compile(r'bet (?:has been |is )?(?:placed|accepted)', re.I)).first.wait_for(timeout=10000)
                    return Placement('confirmation_seen', 'Marathonbet viste bekreftelse. Kontroller ordren i spillhistorikken.')
                except Exception:
                    return Placement('unknown', 'Innsending forsøkt, men ingen entydig bekreftelse. Sjekk spillhistorikken manuelt; ikke prøv igjen automatisk.')
            except CouponCheckError:
                hold_failed_coupon(cancel_event)
                raise
            except Exception:
                if phase[0] not in {'inngangskontroll', 'profil og nettleser', 'kampside',
                                    'innlogging og saldo', 'kampnavn', 'oddsvalg',
                                    'innsending', 'bekreftelse'}:
                    hold_failed_coupon(cancel_event)
                raise
            finally:
                context.close()


def submit_single(*, event_url, home, away, selection, expected_odds, stake, currency,
                  cancel_event=None):
    """Return a fixed, safe failure stage; never expose page text or retry."""
    phase = ['inngangskontroll']
    try:
        return _submit_single(event_url=event_url, home=home, away=away,
                              selection=selection, expected_odds=expected_odds,
                              stake=stake, currency=currency,
                              cancel_event=cancel_event, phase=phase)
    except BalanceCheckError as error:
        if phase[0] in {'innlogging og saldo', 'kampnavn', 'oddsvalg'}:
            return Placement('skipped', f'{error} Ingen kupong ble åpnet.')
        return Placement('unknown', f'Nettleserflyten feilet ved {phase[0]}. '
                         'Sjekk spillhistorikken manuelt; ingen automatisk ny innsending.')
    except CouponCheckError as error:
        # Every CouponCheckError is raised before the Place Bet click.
        return Placement('skipped', f'{error} Ingen innsending ble forsøkt; '
                         'ingen automatisk ny innsending på denne kampen.')
    except Exception:
        if phase[0] in {'inngangskontroll', 'profil og nettleser', 'kampside',
                        'innlogging og saldo', 'kampnavn', 'oddsvalg'}:
            return Placement('skipped', f'Kontroll feilet før oddsvalg ({phase[0]}). Ingen kupong ble åpnet.')
        return Placement('unknown', f'Nettleserflyten feilet ved {phase[0]}. '
                         'Sjekk spillhistorikken manuelt; ingen automatisk ny innsending.')
