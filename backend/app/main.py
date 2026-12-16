from contextlib import asynccontextmanager
import subprocess
import sys

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import exchange, play_log
from .account_window import WEB
from .config import DATA_DIR
from .database import database
from .monitor import monitor

ACCOUNT_SOURCES = set(WEB) | {'cloudbet', 'betfair'}
ORIGINS = [f'http://{host}:{port}' for host in ('localhost', '127.0.0.1') for port in (5173, 5174, 8000)]


@asynccontextmanager
async def lifespan(app):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    exchange.init_orders()
    play_log.init_log()
    await monitor.start()
    try:
        yield
    finally:
        await monitor.stop()


app = FastAPI(title='Odds Insight', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_headers=['Content-Type', 'X-Confirm'],
                   allow_methods=['GET', 'POST'])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost', '127.0.0.1', 'testserver'])


@app.get('/api/health')
async def health():
    return {'status': 'ok'}


@app.get('/api/monitor')
async def status():
    return monitor.status()


@app.post('/api/monitor/{action}')
async def control(action: str, request: Request):
    if request.headers.get('origin') not in ORIGINS + [None] or action not in ('start', 'stop'):
        raise HTTPException(403)
    return await (monitor.start() if action == 'start' else monitor.stop())


def previous_orders(key):
    if key == 'betfair':
        return exchange.history()
    if key == 'marathonbet':
        with database() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='marathonbet_bot_events'").fetchone():
                return [dict(r) for r in db.execute("""SELECT created_at created, selection,
                    decimal_odds odds, stake_amount stake, currency, status FROM marathonbet_bot_events
                    ORDER BY id DESC LIMIT 30""")]
    return []


@app.get('/api/sources/{key}')
async def details(key: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if key not in monitor.rows:
        raise HTTPException(404)
    orders = previous_orders(key) + play_log.history(key)
    orders.sort(key=lambda item: item['created'], reverse=True)
    return dict(picks=monitor.current(key), orders=orders[:30],
                account=monitor.accounts.status(key) if key in ACCOUNT_SOURCES else None,
                funds=monitor.black_funds if key == 'betinasia' else None,
                ticket=exchange.ticket() if key == 'betfair' and not monitor.accounts.busy(key) else None,
                commission=exchange.commission() if key == 'betfair' else None)


@app.post('/api/sources/betinasia/login')
async def sign_in(request: Request):
    if (request.headers.get('origin') not in ORIGINS or not request.client
            or request.client.host not in ('127.0.0.1', '::1')):
        raise HTTPException(403)
    async with monitor.control:
        if not monitor.request_login():
            raise HTTPException(409, 'Start oddshenting først.')
    return {'pending': True}


def local_action(key, request):
    if (request.headers.get('origin') not in ORIGINS or not request.client
            or request.client.host not in ('127.0.0.1', '::1')):
        raise HTTPException(403)
    if key not in monitor.rows:
        raise HTTPException(404)


@app.post('/api/sources/reddice/safari')
def reddice_safari(request: Request):
    local_action('reddice', request)
    if sys.platform != 'darwin':
        raise HTTPException(409, 'Safari-knappen krever macOS. Bruk lenken i stedet.')
    try:
        subprocess.run(['/usr/bin/open', '-b', 'com.apple.Safari', WEB['reddice']['url']],
                       timeout=5, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(503, 'Kunne ikke åpne Safari. Bruk lenken i stedet.') from None
    return {'manual': True}


@app.post('/api/sources/{key}/account')
async def check_account(key: str, request: Request, login: bool = False):
    local_action(key, request)
    if key not in ACCOUNT_SOURCES:
        raise HTTPException(404)
    async with monitor.control:
        if not monitor.running:
            raise HTTPException(409, 'Start henting først.')
        monitor.accounts.start(key, login=login and key == 'betfair')
    return {'pending': True}


@app.post('/api/sources/{key}/review/{pick_id}')
async def review_pick(key: str, pick_id: str, request: Request):
    local_action(key, request)
    if not any(p['id'] == pick_id for p in monitor.current(key)):
        raise HTTPException(409, 'Forslaget har utløpt.')
    if key in ACCOUNT_SOURCES:
        # The explicit review action requests one account check, not a background scan.
        monitor.accounts.start(key, review=True)
    return await play_log.review(monitor,key,pick_id)


@app.post('/api/sources/{key}/receipts')
async def save_receipt(key: str, entry: play_log.Receipt, request: Request):
    local_action(key, request)
    return play_log.record(key, entry)


class Confirmation(BaseModel):
    id: str
    amount: str
    currency: str


@app.post('/api/sources/betfair/confirm')
async def confirm(body: Confirmation, request: Request):
    if (request.headers.get('origin') not in ORIGINS or request.headers.get('x-confirm') != body.id
            or not request.client or request.client.host not in ('127.0.0.1', '::1')):
        raise HTTPException(403)
    pick = next((p for p in monitor.current('betfair') if p['id'] == body.id), None)
    if not pick:
        raise HTTPException(409, 'Forslaget har utløpt.')
    session = exchange.credentials()
    if monitor.accounts.busy('betfair'):
        raise HTTPException(409, 'Vent til kontokontrollen er ferdig.')
    def valid():
        return (not monitor.accounts.busy('betfair') and session == exchange.credentials()
                and pick in monitor.current('betfair'))
    result = await exchange.submit(pick, dict(amount=body.amount, currency=body.currency), valid)
    monitor.accounts.set('betfair', 'Saldo må kontrolleres på nytt etter ordreforsøket.')
    return result


dist = DATA_DIR.parent.parent / 'frontend' / 'dist'
if dist.is_dir():
    app.mount('/', StaticFiles(directory=dist, html=True), name='dashboard')
