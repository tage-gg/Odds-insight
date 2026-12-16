import asyncio
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import database, play_log, account_api
from backend.app.account_window import inspect_account
from backend.app.main import app
from backend.app.monitor import Monitor, now, sources
from backend.app.session_checks import AccountChecks
from backend.tests.test_dashboard import snapshot


class Accounts(unittest.IsolatedAsyncioTestCase):
    async def test_polymarket_signed_read_only_balance(self):
        with patch.dict(os.environ, POLYMARKET_ADDRESS='0x'+'1'*40, POLYMARKET_PASSPHRASE='mock',
                        POLYMARKET_API_SECRET='dGVzdA==',POLYMARKET_API_KEY='mock',
                        POLYMARKET_SIGNATURE_TYPE='2'), patch('backend.app.account_api.httpx.AsyncClient') as client:
            get=client.return_value.__aenter__.return_value.get
            get.return_value = httpx.Response(200,json={'balance':'12345000'},request=httpx.Request('GET','https://example.org'))
            amount, currency = await account_api.poly_funds()
            self.assertEqual((amount,currency),('12.345000','pUSD'))
            self.assertEqual(get.await_args.args[0],'https://clob.polymarket.com/balance-allowance')
            self.assertEqual(get.await_args.kwargs['params']['asset_type'],'COLLATERAL')
            self.assertNotIn('dGVzdA==',str(get.await_args))

    async def test_betfair_missing_and_renewed_session(self):
        with patch.dict(os.environ, BETFAIR_APP_KEY='app',BETFAIR_SESSION_TOKEN=''),patch('backend.app.account_api.httpx.AsyncClient') as client:
            get=client.return_value.__aenter__.return_value.get
            self.assertIn('betfair',sources())
            session = account_api.BetfairSession()
            with self.assertRaises(account_api.SessionExpired):
                await session.refresh()
            get.return_value = httpx.Response(200,json={'status':'SUCCESS','token':'renewed'},
                                              request=httpx.Request('GET','https://example.org'))
            await session.refresh('login')
            await session.refresh()
            self.assertEqual(session.credentials(),('app','renewed'))
            get.assert_awaited_once()

    async def test_only_one_window_on_expiry(self):
        checks = AccountChecks()
        with patch.object(account_api.betfair_session,'login',return_value=False) as login:
            checks.expired()
            checks.expired()
            await checks.tasks['betfair']
            checks.expired()
            login.assert_awaited_once()
            self.assertFalse(checks.busy('betfair'))
            await checks.stop()

    async def test_web_check_cancel_and_no_account_info_in_overview(self):
        monitor=Monitor()
        pending=asyncio.Event()
        async def wait(key):
            await pending.wait()
        with patch('backend.app.account_window.check',side_effect=wait) as check:
            monitor.accounts.start('norsk_tipping')
            monitor.accounts.start('norsk_tipping')
            await asyncio.sleep(0)
            check.assert_awaited_once()
            task=monitor.accounts.tasks['norsk_tipping']
            await monitor.stop()
            self.assertTrue(task.cancelled())
            self.assertFalse(monitor.accounts.states)

    async def test_untrusted_page_or_ambiguous_balance_rejected(self):
        page=MagicMock(url='https://not-reddice.com')
        self.assertIsNone(await inspect_account('reddice',page,{}))
        page.url='https://www.reddice.com/'
        locator=page.get_by_text.return_value
        locator.count=AsyncMock(return_value=1)
        locator.is_visible=AsyncMock(return_value=True)
        locator.inner_text=AsyncMock(return_value='Saldo: 10,55 NOK')
        self.assertEqual(await inspect_account('reddice',page,{}),('10.55','NOK'))
        locator.inner_text.return_value='Saldo: 150'
        self.assertEqual(await inspect_account('reddice',page,{}),(None,None))


class Reviews(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db=patch.object(database,'DATABASE_PATH',Path(temp.name)/'test.db')
        db.start()
        self.addCleanup(db.stop)
        play_log.init_log()
        self.quotes=snapshot('reddice',now(),2.4)
        q=self.quotes[0]
        self.pick=dict(id='f'*64,source='reddice',home=q.home_team,away=q.away_team,
                       kickoff=q.kickoff,odds=q.decimal_odds,quote_id=q.id,selection=q.selection)
        self.fetch=AsyncMock(return_value=(self.quotes,0))
        self.monitor=SimpleNamespace(current=lambda key:[self.pick],fetch_locks={},
            providers={'reddice':('RedDice',SimpleNamespace(fetch_quotes=self.fetch))})

    async def test_change_withdrawal_and_stale_price_block_review(self):
        q=self.quotes[0]
        for updated in ([],[q,q],[q.model_copy(update={'decimal_odds':2.3})],
                        [q.model_copy(update={'observed_at':now()-timedelta(minutes=2)})]):
            self.fetch.return_value=(updated,0)
            with self.assertRaises(HTTPException):
                await play_log.review(self.monitor,'reddice',self.pick['id'])
        self.assertEqual(play_log.history('reddice'),[])

    async def test_receipt_must_be_explicit_unique_and_source_scoped(self):
        await play_log.review(self.monitor,'reddice',self.pick['id'])
        self.assertEqual(play_log.history('reddice'),[])
        entry=play_log.Receipt(id=self.pick['id'],stake='3',currency='EUR',receipt='1234',odds='2.35')
        with self.assertRaises(HTTPException):
            play_log.record('betfair',entry)
        play_log.record('reddice',entry)
        with self.assertRaises(HTTPException):
            play_log.record('reddice',entry)
        record,=play_log.history('reddice')
        self.assertEqual(record['status'],'Egenregistrert')
        self.assertEqual(record['odds'],2.35)

    def test_account_action_requires_local_origin(self):
        with patch('backend.app.monitor.sources',return_value={'reddice':('RedDice',SimpleNamespace(fetch_quotes=self.fetch))}), \
                patch('backend.app.account_window.check',return_value=('23.00','EUR')), \
                TestClient(app,base_url='http://127.0.0.1:8000',client=('127.0.0.1',5001)) as client:
            path='/api/sources/reddice'
            self.assertEqual(client.post(path+'/account',headers={'origin':'https://other.example'}).status_code,403)
            self.assertEqual(client.post(path+'/account',headers={'origin':'http://127.0.0.1:8000'}).status_code,200)
            self.assertEqual(client.get(path).json()['account']['funds']['amount'],'23.00')
            self.assertNotIn('23.00',client.get('/api/monitor').text)

class WindowLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_close_window_on_cancellation(self):
        from backend.app import account_window
        started=asyncio.Event()
        async def blocked(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()
        with tempfile.TemporaryDirectory() as temp, patch.object(account_window,'DATA_DIR',Path(temp)), \
             patch('playwright.async_api.async_playwright') as driver:
            browser=driver.return_value.__aenter__.return_value.chromium
            context=MagicMock()
            context.close=AsyncMock()
            page=MagicMock()
            page.goto=blocked
            context.pages=[page]
            browser.launch_persistent_context=AsyncMock(return_value=context)
            checks=AccountChecks()
            checks.start('norsk_tipping')
            await asyncio.wait_for(started.wait(),2)
            await checks.stop()
            context.close.assert_awaited_once()

    async def test_recent_web_balance_reused_only_on_review(self):
        checks=AccountChecks()
        with patch('backend.app.account_window.check',return_value=('12.00','NOK')) as read:
            checks.set('norsk_tipping','OK','11.00','NOK')
            checks.start('norsk_tipping',review=True)
            self.assertFalse(checks.busy('norsk_tipping'))
            checks.start('norsk_tipping')
            await checks.tasks['norsk_tipping']
            read.assert_awaited_once()
            self.assertEqual(checks.status('norsk_tipping')['funds']['amount'],'12.00')
            self.assertIsNone(checks.status('reddice')['funds'])
            await checks.stop()
