"""Local account snapshots. Browser credentials never enter the API or database."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re

from fastapi import APIRouter, HTTPException, Request, Response

from .bookmakers import BOOKMAKERS
from .database import database

ACCOUNTS = {
    **BOOKMAKERS,
    'pinnacle': {'name': 'Pinnacle', 'url': 'https://www.pinnacle.com/', 'host': 'pinnacle.com'},
    'betfair': {'name': 'Betfair Exchange', 'url': 'https://www.betfair.com/exchange/', 'host': 'betfair.com'},
}
router = APIRouter(prefix='/api/accounts', tags=['accounts'])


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


def save_balance(account_id, amount, currency, source, *, checks_passed=False):
    if account_id not in ACCOUNTS or currency not in {'EUR', 'USD', 'NOK', 'GBP', 'SEK', 'DKK', 'USDC'} or source not in {'browser', 'manual'}:
        raise ValueError('Ugyldig konto, valuta eller kilde.')
    amount = parse_amount(amount, '.', '')
    with database() as connection:
        connection.execute('''INSERT INTO account_balances
            (account_id, amount, currency, source, observed_at, error, checks_passed)
            VALUES (?, ?, ?, ?, ?, NULL, ?)
            ON CONFLICT(account_id) DO UPDATE SET amount=excluded.amount,
            currency=excluded.currency, source=excluded.source,
            observed_at=excluded.observed_at, error=NULL, checks_passed=excluded.checks_passed''',
            (account_id, amount, currency, source, datetime.now(timezone.utc).isoformat(), int(checks_passed and source == 'browser')))


def record_error(account_id, detail=None):
    with database() as connection:
        connection.execute('''INSERT INTO account_balances(account_id, error) VALUES (?, ?)
            ON CONFLICT(account_id) DO UPDATE SET error=excluded.error''',
            (account_id, detail or 'Saldo kunne ikke leses. Kontroller innlogging og saldofelt lokalt.'))


def list_accounts(now=None):
    now = now or datetime.now(timezone.utc)
    with database() as connection:
        rows = {row['account_id']: dict(row) for row in connection.execute('SELECT * FROM account_balances')}
    result = []
    for key, config in ACCOUNTS.items():
        row = rows.get(key, {})
        observed = row.get('observed_at')
        stale = not observed or now - datetime.fromisoformat(observed) > timedelta(minutes=5)
        result.append({'id': key, 'name': config['name'], 'amount': row.get('amount'),
                       'currency': row.get('currency'), 'source': row.get('source'),
                       'observed_at': observed, 'error': row.get('error'),
                       'checks_passed': bool(row.get('checks_passed')) and not stale and not bool(row.get('error')),
                       'status': 'error' if row.get('error') else 'not_connected' if not observed else 'stale' if stale else 'fresh'})
    return result


@router.get('')
def accounts(request: Request, response: Response):
    if not request.client or request.client.host not in {'127.0.0.1', '::1', 'testclient'}:
        raise HTTPException(403, 'Saldo er kun tilgjengelig lokalt.')
    response.headers['Cache-Control'] = 'no-store'
    return list_accounts()
