"""Review a single candidate and record user-confirmed external receipts separately."""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import sqlite3

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .database import database
from .providers import betway, cloudbet, marathonbet, norsk_tipping


def init_log():
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS reviewed_picks (
            id TEXT PRIMARY KEY, source TEXT NOT NULL, fixture TEXT NOT NULL, selection TEXT NOT NULL,
            checked TEXT NOT NULL, offered REAL NOT NULL, kickoff TEXT NOT NULL,
            created TEXT, stake TEXT, currency TEXT, odds REAL, receipt TEXT,
            UNIQUE(source, receipt))""")
        db.execute("DELETE FROM reviewed_picks WHERE created IS NULL AND datetime(checked) < datetime('now','-2 days')")


class Receipt(BaseModel):
    id: str = Field(pattern=r'^[0-9a-f]{64}$')
    receipt: str = Field(min_length=1, max_length=100, pattern=r'^[a-zA-Z0-9._:/-]+$')
    odds: Decimal = Field(gt=1, le=1000, max_digits=12, decimal_places=8)
    stake: Decimal = Field(gt=0, le=100000000, max_digits=17, decimal_places=8)
    currency: str = Field(pattern=r'^(EUR|NOK|USD|GBP|SEK|DKK|pUSD|USDC|BTC|ETH|USDT|LTC|DOGE|XRP|SOL|BCH|TRX)$')


def record(key, entry):
    try:
        with database() as db:
            result = db.execute("""UPDATE reviewed_picks SET created=?, stake=?, currency=?, odds=?, receipt=?
                WHERE source=? AND id=? AND created IS NULL""",
                (datetime.now(timezone.utc).isoformat(), str(entry.stake), entry.currency,
                 float(entry.odds), entry.receipt, key, entry.id))
            if result.rowcount != 1:
                raise HTTPException(409, 'Kontrollen mangler eller spillet er allerede registrert.')
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'Kvitteringen er allerede registrert.') from None
    return {'saved':True}


def history(key):
    with database() as db:
        return [dict(row) for row in db.execute("""SELECT created, fixture, selection, odds, stake,
            currency, receipt, 'Egenregistrert' AS status FROM reviewed_picks
            WHERE source=? AND created IS NOT NULL ORDER BY created DESC LIMIT 30""", (key,))]


async def review(monitor, key, pick_id):
    pick = next((p for p in monitor.current(key) if p['id'] == pick_id), None)
    if not pick:
        raise HTTPException(409, 'Forslaget har utløpt. Vent på neste runde.')
    lock = monitor.fetch_locks.setdefault(key, asyncio.Lock())
    if lock.locked() or (key == 'betinasia' and monitor.logging_in):
        raise HTTPException(409, 'Henting eller innlogging pågår. Prøv igjen.')
    adapter = monitor.providers[key][1]
    start = datetime.now(timezone.utc)
    try:
        async with lock, asyncio.timeout(35):
            if adapter in (betway, marathonbet, cloudbet):
                quotes, _ = await adapter.fetch_quotes(quote_id=pick['quote_id'])
            elif adapter is norsk_tipping:
                quotes, _ = await adapter.fetch_quotes(kickoff=pick['kickoff'])
            else:
                quotes, _ = await adapter.fetch_quotes()
    except Exception:
        raise HTTPException(502, 'Kunne ikke kontrollere prisen. Ingen ordre sendt.') from None
    stamp = datetime.now(timezone.utc)
    matches = [q for q in quotes if q.id == pick['quote_id'] and q.market == '1X2'
               and q.kickoff == pick['kickoff'] and q.home_team == pick['home'] and q.away_team == pick['away']
               and q.selection == pick['selection'] and start - timedelta(seconds=2) <= q.observed_at <= stamp
               and stamp - q.observed_at < timedelta(seconds=15)]
    if (len(matches) != 1 or matches[0].decimal_odds != pick['odds']
            or pick not in monitor.current(key)):
        raise HTTPException(409, 'Oddsen ble endret, utløp eller kunne ikke bekreftes. Vent på neste runde.')
    with database() as db:
        db.execute("""INSERT INTO reviewed_picks(id,source,fixture,selection,checked,offered,kickoff)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET checked=excluded.checked
            WHERE reviewed_picks.created IS NULL""",
            (pick_id,key,pick['home']+' – '+pick['away'],pick['selection'],stamp.isoformat(),
             pick['odds'],pick['kickoff'].isoformat()))
        if db.execute('SELECT created FROM reviewed_picks WHERE id=?',(pick_id,)).fetchone()['created']:
            raise HTTPException(409, 'Spillet er allerede registrert.')
    return {'checked':stamp,'pick':pick}
