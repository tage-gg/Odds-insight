"""Optional Betfair Exchange REST client. Only a confirmed ticket can submit an order."""
import asyncio
import os
import re
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
from fastapi import HTTPException

from .database import database
from .account_api import betfair_session, SessionExpired
from .providers.betfair import catalogue, utcnow, URL, BetfairError
from .models import MarketQuote


credentials = betfair_session.credentials


def commission():
    value = os.getenv('BETFAIR_COMMISSION_PERCENT', '')
    if re.fullmatch(r'\d{1,2}(\.\d{1,4})?', value):
        return float(value) / 100


def ticket():
    amount = os.getenv('BETFAIR_STAKE', '')
    currency = os.getenv('BETFAIR_CURRENCY', '')
    if (os.getenv('BETFAIR_LIVE') == 'true' and all(credentials()) and commission() is not None
            and re.fullmatch('[A-Z]{3}', currency) and re.fullmatch(r'\d{1,6}(\.\d{1,2})?', amount)
            and Decimal(amount) > 0):
        return dict(amount=amount, currency=currency)


def client():
    key, token = credentials()
    return httpx.AsyncClient(base_url='https://api.betfair.com/exchange/', timeout=8,
                             headers={'X-Application': key, 'X-Authentication': token})


async def call(api, method, **data):
    service = 'account' if method.startswith('getAccount') else 'betting'
    response = await api.post(f'{service}/rest/v1.0/{method}/', json=data)
    if response.status_code in (400,401,403) and 'INVALID_SESSION_INFORMATION' in response.text:
        raise SessionExpired()
    response.raise_for_status()
    return response.json()


async def books(api, ids):
    rows = await call(api, 'listMarketBook', marketIds=ids,
                      priceProjection={'priceData': ['EX_BEST_OFFERS'], 'exBestOffersOverrides': {'bestPricesDepth': 1}})
    if not isinstance(rows, list) or any(row['marketId'] not in ids for row in rows):
        raise ValueError()
    if any(row.get('isMarketDataDelayed') is not False for row in rows):
        raise BetfairError('Forsinkede priser avvist. Sjekk Live App Key.')
    return [row for row in rows if row.get('status') == 'OPEN' and row.get('inplay') is False]


def prices(row):
    return {r['selectionId']: r['ex']['availableToBack'][0] for r in row['runners']
            if r['status'] == 'ACTIVE' and r.get('ex', {}).get('availableToBack')}


async def balance(api):
    details = await call(api, 'getAccountDetails')
    funds = await call(api, 'getAccountFunds')
    amount = Decimal(str(funds['availableToBetBalance']))
    currency = details['currencyCode']
    if not amount.is_finite() or not re.fullmatch('[A-Z]{3}', currency):
        raise ValueError()
    return amount, currency


async def fetch_quotes():
    await betfair_session.refresh()
    try:
        metadata = await catalogue(*credentials())
    except httpx.HTTPStatusError as exc:
        if 'INVALID_SESSION_INFORMATION' in exc.response.text:
            raise SessionExpired() from None
        raise
    ids, quotes = list(metadata), []
    async with client() as api:
        for offset in range(0, len(ids), 40):
            observed = utcnow()
            for row in await books(api, ids[offset:offset + 40]):
                mid = row['marketId']
                meta, ladder = metadata[mid], prices(row)
                if ladder.keys() != meta['selections'].keys():
                    continue
                for sid, label in meta['selections'].items():
                    quotes.append(MarketQuote(id=f'betfair:{mid}:{sid}', event_id=f'betfair:{mid}',
                        home_team=meta['home'], away_team=meta['away'], league=meta['league'],
                        kickoff=meta['kickoff'], market='1X2', selection=label,
                        decimal_odds=ladder[sid]['price'], observed_at=observed, source_url=URL))
    return quotes, 0


def init_orders():
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS exchange_orders (
            market TEXT PRIMARY KEY, ref TEXT UNIQUE, created TEXT, fixture TEXT, selection TEXT,
            odds REAL, stake TEXT, currency TEXT, status TEXT, receipt TEXT)""")


def history():
    with database() as db:
        return [dict(row) for row in db.execute('SELECT * FROM exchange_orders ORDER BY created DESC LIMIT 30')]


lock = asyncio.Lock()


async def submit(pick, expected, still_current):
    async with lock:
        if not expected or expected != ticket() or pick['source'] != 'betfair':
            raise HTTPException(403, 'Ordre er deaktivert eller innstillingene er endret.')
        _, mid, sid = pick['quote_id'].split(':')
        stake = Decimal(expected['amount'])
        with database() as db:
            if db.execute("SELECT 1 FROM exchange_orders WHERE market=? OR status='Uavklart'", (mid,)).fetchone():
                raise HTTPException(409, 'Tidligere forsøk på markedet eller en uavklart ordre. Sjekk Betfair.')
        async with client() as api:
            try:
                available, currency = await balance(api)
                if currency != expected['currency'] or available < stake:
                    raise HTTPException(409, 'Feil valuta eller utilstrekkelig saldo.')
                row, = await books(api, [mid])
                offer = prices(row)[int(sid)]
                if offer['price'] != pick['odds'] or Decimal(str(offer['size'])) < stake:
                    raise HTTPException(409, 'Pris eller tilgjengelig beløp er endret.')
                version = row['version']
                if type(version) is not int or version < 0:
                    raise ValueError()
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(502, 'Kunne ikke bekrefte konto og marked. Ingen ordre sendt.') from None
            if not still_current() or utcnow() + timedelta(seconds=5) >= pick['expires']:
                raise HTTPException(409, 'Forslaget har utløpt.')
            ref = uuid4().hex
            instruction = dict(selectionId=int(sid), side='BACK', orderType='LIMIT', handicap=0,
                customerOrderRef=ref, limitOrder=dict(price=pick['odds'], size=float(stake),
                    persistenceType='LAPSE', timeInForce='FILL_OR_KILL'))
            with database() as db:
                db.execute('INSERT INTO exchange_orders VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (mid, ref, utcnow().isoformat(), pick['home']+' – '+pick['away'],
                            pick['selection'], pick['odds'], str(stake), expected['currency'], 'Uavklart', None))
            # Commit the reservation before sending. Never retry an ambiguous response.
            status, receipt = 'Uavklart', None
            try:
                result = await call(api, 'placeOrders', marketId=mid, customerRef=ref,
                                    instructions=[instruction], marketVersion={'version': version})
                report, = result['instructionReports']
                if (result['marketId'] == mid and result['status'] == report['status'] == 'SUCCESS'
                        and report.get('betId') and report['instruction']['selectionId'] == int(sid)):
                    receipt = report['betId']
                    matched = Decimal(str(report['sizeMatched']))
                    if matched == stake:
                        status = 'Matchet'
                    elif matched == 0 and report.get('orderStatus') == 'EXECUTION_COMPLETE':
                        status = 'Ikke matchet'
            except Exception:
                pass
            with database() as db:
                db.execute('UPDATE exchange_orders SET status=?, receipt=? WHERE ref=?', (status, receipt, ref))
            return dict(status=status, receipt=receipt)
