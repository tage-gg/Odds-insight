import asyncio
import os
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import database, exchange
from backend.app.main import app
from backend.app.monitor import Monitor, now, sources
from backend.app.providers.reddice import ReddiceQuote
from backend.app.shortlist import shortlist


def snapshot(name, stamp, price=2.0):
    return [ReddiceQuote(id=f'{name}:1.123:{i}', event_id=name, league='League', home_team='Home',
            away_team='Away', kickoff=stamp+timedelta(hours=1), market='1X2', selection=label,
            decimal_odds=odds, observed_at=stamp)
            for i,(label,odds) in enumerate(zip(('Home','Uavgjort','Away'),(price,3.4,4)))]


def sample():
    stamp = now()
    return {k:snapshot(k,stamp,2.4 if k=='betfair' else 2) for k in ('betfair','a','b','c')}


class AnalysisTests(unittest.TestCase):
    def test_only_current_unique_complete_markets(self):
        odds = sample()
        pick, = shortlist(odds, now())['betfair']
        self.assertEqual(pick['selection'], 'Home')
        self.assertAlmostEqual(pick['edge'], 2.4*.5/(.5+1/3.4+.25)-1)
        self.assertLess(shortlist(odds,now(),.05)['betfair'][0]['edge'],pick['edge'])
        self.assertFalse(shortlist(odds,now()+timedelta(seconds=91)))
        odds['a'].pop()
        self.assertFalse(shortlist(odds, now()))
        odds['a'] += odds['a']
        self.assertFalse(shortlist(odds, now()))

    def test_no_disabled_sources(self):
        with patch.dict(os.environ,{'BETINASIA_ENABLED':'false','BETWAY_ENABLED':'false'},clear=True):
            self.assertEqual(set(sources()), {'norsk_tipping','reddice','marathonbet','polymarket'})

    def test_dashboard_only(self):
        adapters = {k:(k,SimpleNamespace(fetch_quotes=AsyncMock(return_value=(v,0)))) for k,v in sample().items()}
        with tempfile.TemporaryDirectory() as tmp, patch.object(database,'DATABASE_PATH',Path(tmp)/'test.db'), \
                patch('backend.app.monitor.sources',return_value=adapters), TestClient(app) as client:
            self.assertTrue(client.get('/api/monitor').json()['running'])
            self.assertNotIn('picks',client.get('/api/monitor').text)
            for path in ('/api/sources/betway','/api/accounts','/api/recommendations'):
                self.assertEqual(client.get(path).status_code,404)
            deadline = time.monotonic()+2
            while not client.get('/api/monitor').json()['completed']:
                self.assertLess(time.monotonic(),deadline)
                time.sleep(.005)
            overview = client.get('/api/monitor').json()
            self.assertEqual({r['state'] for r in overview['sources']},{'Running'})
            self.assertNotIn('selection',str(overview))
            choices = client.get('/api/sources/betfair').json()['picks']
            self.assertEqual([p['selection'] for p in choices],['Home'])
            self.assertEqual(client.get('/api/sources/a').json()['picks'],[])
            self.assertEqual(client.post('/api/sources/betfair/confirm',json={
                'id':choices[0]['id'],'currency':'EUR','amount':'2'}).status_code,403)
            self.assertFalse(client.post('/api/monitor/stop').json()['running'])
            self.assertEqual(client.get('/api/sources/betfair').json()['picks'],[])


class LoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_bounded_timeout_stop_and_restart(self):
        async def hang():
            await asyncio.sleep(5)
        good = AsyncMock(return_value=(snapshot('a',now()),0))
        m = Monitor()
        m.interval,m.timeout = .05,.01
        with patch('backend.app.monitor.sources',return_value={
            'a':('A',SimpleNamespace(fetch_quotes=good)), 'b':('B',SimpleNamespace(fetch_quotes=hang))}):
            await m.start()
            first = m.task
            await m.start()
            self.assertIs(first,m.task)
            async with asyncio.timeout(1):
                while good.await_count < 2:
                    await asyncio.sleep(.003)
            self.assertEqual(m.rows['a']['state'],'Running')
            self.assertEqual(m.rows['b']['state'],'Error')
            await m.stop()
            self.assertTrue(first.done())
            self.assertFalse(m.running)


class ExchangeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for item in (patch.object(database,'DATABASE_PATH',Path(tmp.name)/'test.db'),
                     patch.dict(os.environ, BETFAIR_LIVE='true', BETFAIR_APP_KEY='mock',
                        BETFAIR_SESSION_TOKEN='mock', BETFAIR_STAKE='2', BETFAIR_CURRENCY='EUR',
                        BETFAIR_COMMISSION_PERCENT='5')):
            item.start()
            self.addCleanup(item.stop)
        exchange.init_orders()
        self.pick = shortlist(sample(),now())['betfair'][0]
        self.responses = [{'currencyCode':'EUR'},{'availableToBetBalance':10},
            [{'marketId':'1.123','isMarketDataDelayed':False,'status':'OPEN','inplay':False,'version':8,
              'runners':[{'selectionId':0,'status':'ACTIVE','ex':{'availableToBack':[{'price':2.4,'size':20}]}}]}]]
    async def submit(self):
        return await exchange.submit(self.pick,exchange.ticket(),lambda:True)

    async def test_funds_before_order_and_no_duplicate(self):
        report = {'marketId':'1.123','status':'SUCCESS','instructionReports':[
            {'status':'SUCCESS','betId':'123','instruction':{'selectionId':0},'sizeMatched':2}]}
        with patch.object(exchange,'call',side_effect=self.responses+[report]) as call:
            self.assertEqual((await self.submit())['status'],'Matchet')
            with self.assertRaises(HTTPException):
                await self.submit()
            self.assertEqual([c.args[1] for c in call.await_args_list],
                             ['getAccountDetails','getAccountFunds','listMarketBook','placeOrders'])
            self.assertEqual(call.await_args.kwargs['instructions'][0]['limitOrder']['timeInForce'],'FILL_OR_KILL')

    async def test_timeout_blocks_new_attempt(self):
        with patch.object(exchange,'call',side_effect=self.responses+[TimeoutError()]) as call:
            self.assertEqual((await self.submit())['status'],'Uavklart')
            with self.assertRaises(HTTPException):
                await self.submit()
            self.assertEqual(call.await_count,4)

    async def test_no_submission_with_delayed_data_or_low_balance(self):
        self.responses[2][0]['isMarketDataDelayed'] = True
        for responses in (self.responses,[self.responses[0],{'availableToBetBalance':1}]):
            with patch.object(exchange,'call',side_effect=responses) as call, self.assertRaises(HTTPException):
                await self.submit()
            self.assertNotIn('placeOrders',[c.args[1] for c in call.await_args_list])
        self.assertFalse(exchange.history())
