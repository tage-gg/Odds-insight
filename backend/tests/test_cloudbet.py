import os
import unittest
from datetime import timedelta
from unittest.mock import patch

import httpx

from backend.app.monitor import Monitor, now, sources
from backend.app.providers import cloudbet
from backend.app.shortlist import shortlist
from backend.tests.test_dashboard import snapshot


def event(stamp):
    rows = [dict(outcome=k, price=p, status='SELECTION_ENABLED', side='BACK')
            for k, p in zip(('home', 'draw', 'away'), (2.4, 3.4, 4))]
    return dict(id=42, status='TRADING', sport={'key': 'soccer'},
                startTime=(stamp + timedelta(hours=1)).isoformat(),
                home={'name': 'Home'}, away={'name': 'Away'},
                markets={'soccer.match_odds': {'submarkets': {'period=ft': {'selections': rows}}}})


@patch.dict(os.environ, CLOUDBET_API_KEY='test.secret')
class CloudbetTests(unittest.IsolatedAsyncioTestCase):
    def mock_api(self, handler):
        make = httpx.AsyncClient
        return patch.object(httpx, 'AsyncClient', lambda **kw: make(transport=httpx.MockTransport(handler), **kw))

    def test_sources(self):
        self.assertIs(sources()['cloudbet'][1], cloudbet)
        with patch.dict(os.environ, CLOUDBET_API_KEY=' '):
            self.assertNotIn('cloudbet', sources())

    def test_reject_invalid_markets(self):
        stamp = now()
        e = event(stamp)
        rows = e['markets'][cloudbet.MARKET]['submarkets']['period=ft']['selections']
        for change in ({'status': 'SELECTION_DISABLED'}, {'side': 'LAY'}, {'price': 1},
                       {'outcome': 'away'}, {'price': 'nan'}):
            rows[0] = dict(rows[0], **change)
            self.assertFalse(cloudbet.normalize([e], stamp)[0])
            rows[0] = dict(outcome='home', price=2.4, status='SELECTION_ENABLED')
        for change in ({'status': 'TRADING_LIVE'}, {'startTime': stamp.isoformat()}, {'markets': {}}):
            self.assertFalse(cloudbet.normalize([dict(e, **change)], stamp)[0])

    async def test_poll_compare_and_recheck(self):
        stamp = now()
        e = event(stamp)

        def handler(req):
            self.assertEqual(req.method, 'GET')
            self.assertEqual(req.headers['X-API-Key'], 'test.secret')
            self.assertNotIn('test.secret', str(req.url))
            if req.url.path == '/pub/v2/odds/events':
                self.assertEqual(req.url.params['sport'], 'soccer')
                return httpx.Response(200, json={'competitions': [{'name': 'League', 'events': [e]}]})
            self.assertEqual(req.url.path, '/pub/v2/odds/events/42')
            return httpx.Response(200, json=e)

        with self.mock_api(handler):
            monitor = Monitor()
            monitor.sync_sources()
            books = {k: snapshot(k, stamp) for k in 'abc'}
            await monitor.fetch('cloudbet', cloudbet, books)
            self.assertEqual(monitor.rows['cloudbet']['state'], 'Running')
            pick, = shortlist(books, now())['cloudbet']
            quotes, _ = await cloudbet.fetch_quotes(quote_id=pick['quote_id'])
            self.assertEqual(quotes[0].id, pick['quote_id'])
            self.assertEqual(quotes[0].decimal_odds, pick['odds'])

    async def test_account(self):
        def handler(req):
            if req.url.path.endswith('/currencies'):
                return httpx.Response(200, json={'currencies': ['BTC', 'PLAY_EUR', 'BONUS_EUR', 'ETH']})
            self.assertIn(req.url.path, ['/pub/v1/account/currencies/BTC/balance',
                                         '/pub/v1/account/currencies/ETH/balance'])
            return httpx.Response(200, json={'amount': '0.002' if 'BTC' in req.url.path else '0'})
        checks = Monitor().accounts
        with self.mock_api(handler):
            await checks._run('cloudbet', False)
        self.assertEqual(checks.status('cloudbet')['funds']['amount'], '0.002')
        self.assertEqual(checks.status('cloudbet')['funds']['currency'], 'BTC')

    async def test_safe_diagnostics(self):
        for code, message in [(401, 'avviste'), (429, 'begrenset'), (500, 'gyldige')]:
            with self.mock_api(lambda req: httpx.Response(code, text='test.secret')):
                with self.assertRaisesRegex(cloudbet.CloudbetError, message) as caught:
                    await cloudbet.fetch_quotes()
                self.assertNotIn('test.secret', str(caught.exception))

    async def test_alternate_filter(self):
        def handler(req):
            e = event(now())
            market = e['markets'].pop(cloudbet.MARKET)
            if req.url.params['markets'] == 'soccer.matchOdds':
                e['markets']['soccer.matchOdds'] = market
            return httpx.Response(200, json={'events': [e]})
        with self.mock_api(handler):
            quotes, skipped = await cloudbet.fetch_quotes()
        self.assertEqual((len(quotes), skipped), (3, 0))

    async def test_no_coverage_is_distinct_from_auth_and_format_errors(self):
        e = event(now())
        market = e['markets'][cloudbet.MARKET]
        for row in market['submarkets']['period=ft']['selections']:
            row.update(status='SELECTION_DISABLED', price=0)
        monitor = Monitor()
        monitor.sync_sources()
        with self.mock_api(lambda req: httpx.Response(200, json={'events': [e]})):
            for markets, state, reason in [({cloudbet.MARKET: market}, 'Ingen odds', 'deaktivert alle 3'),
                                           ({}, 'Ingen odds', 'uten 1X2-marked'),
                                           ({cloudbet.MARKET: {'submarkets': {'period=ht': {}}}}, 'Error', 'period=ft')]:
                e['markets'] = markets
                books = {}
                await monitor.fetch('cloudbet', cloudbet, books)
                self.assertFalse(books)
                self.assertEqual(monitor.rows['cloudbet']['state'], state)
                self.assertIn(reason, monitor.rows['cloudbet']['error'])

    def test_bulk_feed_without_start_or_sport(self):
        stamp = now()
        e = event(stamp)
        del e['sport']
        e['cutoffTime'] = e.pop('startTime')
        quotes, skipped = cloudbet.normalize({'competitions': [{'events': [e]}]}, stamp)
        self.assertEqual((len(quotes), skipped), (3, 0))
        books = {k: snapshot(k, stamp) for k in 'abc'}
        self.assertIn('cloudbet', shortlist(dict(books, cloudbet=quotes), stamp))
        e['cutoffTime'] = (stamp + timedelta(minutes=55)).isoformat()
        early, _ = cloudbet.normalize([e], stamp)
        self.assertFalse(shortlist(dict(books, cloudbet=early), stamp))
        e['startTime'] = (stamp + timedelta(hours=1)).isoformat()
        self.assertEqual(cloudbet.parse_event(e, stamp)[0].kickoff, quotes[0].kickoff)
        e['cutoffTime'] = stamp.isoformat()
        self.assertFalse(cloudbet.parse_event(e, stamp))
        del e['startTime']
        self.assertFalse(cloudbet.parse_event(e, stamp))
        del e['cutoffTime']
        self.assertFalse(cloudbet.normalize([e], stamp)[0])
