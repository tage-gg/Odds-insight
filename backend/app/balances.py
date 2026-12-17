"""Balance parsing and selectors for interactive account checks."""
from decimal import Decimal, InvalidOperation
import re

MARATHON_AVAILABLE_CONFIG = {
    'url': 'https://new.marathonbet.com/en/account/history/betting',
    'selector': '[data-test="balance-content"] [data-test="value--main"]',
    'authenticated_selector': '[data-test="desktop-profile"] [data-test="button--outline--secondary--logout"]',
    'currency_selector': '[data-test="appheader--desktopview"] [data-test="balance-amount"]',
}

POLYMARKET_CASH_CONFIG = {
    'url': 'https://polymarket.com/portfolio',
    'selector': 'role=link[name="Cash"]',
    'authenticated_selector': 'role=button[name="Open user menu"]',
    'currency_selector': 'role=link[name="Cash"]',
}

BETWAY_CASH_CONFIG = {
    'url': 'https://betway.com/g/en/sports',
    'selector': '[data-testid="cash_balance"]',
    'authenticated_selector': '[data-testid="user-avatar"]',
    'currency_selector': '[data-testid="cash_balance"]',
}

NORSK_TIPPING_SALDO_CONFIG = {
    'url': 'https://www.norsk-tipping.no/sport/oddsen',
    'selector': 'section:has(> h3:text-is("Saldo")) p[aria-live="assertive"] span[aria-hidden="true"]',
    'authenticated_selector': 'role=button[name="Logg ut"]',
    'currency_selector': 'section:has(> h3:text-is("Saldo")) p[aria-live="assertive"] span.sr-only',
}


class BalanceCheckError(ValueError):
    """Only fixed, non-sensitive diagnostics may be exposed to the frontend."""


def parse_amount(text, decimal_separator='.', group_separator=','):
    """Accept exactly one nonnegative amount; never guess locale or sum wallets."""
    if decimal_separator not in ('.', ',') or group_separator not in ('.', ',', ' ', '') or decimal_separator == group_separator:
        raise ValueError('Ugyldige tallseparatorer.')
    text = text.replace('\xa0', ' ').replace('\u202f', ' ').strip()
    # Only known currency labels may surround the amount. Other text fails closed.
    text = re.sub(r'^(?:EUR|USDC|USD|NOK|GBP|SEK|DKK|€|\$|£|kr)\s*', '', text, flags=re.I)
    text = re.sub(r'\s*(?:EUR|USDC|USD|NOK|GBP|SEK|DKK|€|\$|£|kr)$', '', text, flags=re.I)
    d, g = re.escape(decimal_separator), re.escape(group_separator)
    integer = rf'(?:\d{{1,3}}(?:{g}\d{{3}})+|\d+)' if g else r'\d+'
    if not re.fullmatch(rf'{integer}(?:{d}\d{{1,6}})?', text):
        raise ValueError('Saldofeltet må inneholde nøyaktig ett positivt beløp eller null.')
    normalized = text.replace(group_separator, '') if group_separator else text
    try:
        value = Decimal(normalized.replace(decimal_separator, '.'))
    except InvalidOperation:
        raise ValueError('Ugyldig saldo.') from None
    if not value.is_finite() or value < 0 or value > Decimal('1000000000000'):
        raise ValueError('Ugyldig saldo.')
    return str(value)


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
