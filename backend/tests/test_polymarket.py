import copy
import json
import unittest
import httpx
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
from backend.app.providers.polymarket import normalize_api, fetch_quotes, fetch_book_prices

NOW = datetime(2026, 9, 29, 9, 55, tzinfo=timezone.utc)
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/polymarket_soccer.json').read_text())


class ParserTests(unittest.TestCase):
    def test_recorded_prices_use_ask_and_fees_not_midpoint(self):
        quotes, skipped = normalize_api(FIXTURE, NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual([q.selection for q in quotes], ['FK Livyi Bereh', 'Uavgjort', 'FK Zorya Luhansk'])
        self.assertAlmostEqual(quotes[0].decimal_odds, 1 / (.95 + .05 * .95 * .05))
        self.assertLess(quotes[0].observed_at, NOW)
        self.assertEqual(len({q.observed_at for q in quotes}), 1)
        data = copy.deepcopy(FIXTURE)
        data[0]['markets'][0]['feesEnabled'] = False
        self.assertAlmostEqual(normalize_api(data, NOW)[0][0].decimal_odds, 1 / .95)

    def test_ineligible_or_incomplete_market_rejects_whole_match(self):
        for field, value in [('sportsMarketType', 'soccer_halftime_result'), ('active', False),
                ('closed', True), ('acceptingOrders', False), ('bestAsk', 0), ('bestAsk', 1),
                ('bestAsk', True), ('bestAsk', 'NaN'), ('updatedAt', '2026-09-28T10:00:00Z'),
                ('updatedAt', '2026-09-30T10:00:00Z'), ('feesEnabled', None),
                ('feeSchedule', {'rate': .05, 'exponent': 2}), ('description', 'Includes extra time'),
                ('outcomes', '["No", "Yes"]'), ('marketMetadata', {})]:
            with self.subTest(field=field, value=value):
                data = copy.deepcopy(FIXTURE)
                data[0]['markets'][0][field] = value
                self.assertEqual(normalize_api(data, NOW), ([], 1))
        for field, value in [('live', True), ('ended', True), ('tags', []), ('teams', []),
                ('startTime', '2020-01-01T00:00:00Z')]:
            data = copy.deepcopy(FIXTURE)
            data[0][field] = value
            self.assertEqual(normalize_api(data, NOW), ([], 1))


class FetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_cursor_pagination_follows_even_short_pages(self):
        with patch('backend.app.providers.polymarket.request_payload', AsyncMock(side_effect=[
                {'events': FIXTURE, 'next_cursor': 'next'}, {'events': []}])) as request, patch(
                'backend.app.providers.polymarket.normalize_api', side_effect=lambda p, **k: normalize_api(p, NOW, **k)), patch(
                'backend.app.providers.polymarket.fetch_book_prices', AsyncMock(return_value={m['id']: (.5, NOW) for m in FIXTURE[0]['markets']})):
            quotes, _ = await fetch_quotes()
        self.assertEqual(len(quotes), 3)
        self.assertEqual(request.await_args_list[1].args[1], 'next')

    async def test_repeated_cursor_bad_payload_and_empty_feed_fail(self):
        for pages in [[{'events': FIXTURE, 'next_cursor': 'x'}, {'events': [], 'next_cursor': 'x'}],
                      [{'events': []}], [{'bad': []}], [{'events': FIXTURE, 'next_cursor': 'x'},
                      {'events': FIXTURE}]]:
            with patch('backend.app.providers.polymarket.request_payload', AsyncMock(side_effect=pages)), patch(
                    'backend.app.providers.polymarket.normalize_api', side_effect=lambda p, **k: normalize_api(p, NOW, **k)), patch(
                'backend.app.providers.polymarket.fetch_book_prices', AsyncMock(return_value={m['id']: (.5, NOW) for m in FIXTURE[0]['markets']})):
                with self.assertRaises(RuntimeError):
                    await fetch_quotes()


class CurrentOrderBookTests(unittest.IsolatedAsyncioTestCase):
    def events(self, kickoff=None):
        data = copy.deepcopy(FIXTURE)
        data[0]['startTime'] = (kickoff or datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
        for m in data[0]['markets']:
            m['gameStartTime'] = data[0]['startTime']
        for i, m in enumerate(data[0]['markets']):
            m['clobTokenIds'] = json.dumps([str(100 + i), str(200 + i)])
        return data

    def books(self):
        return [{'asset_id': str(100+i), 'timestamp': '1000000000000', 'asks': [
                    {'price': '.9', 'size': '10'}, {'price': '.4', 'size': '5'},
                    {'price': '.1', 'size': '0'}]} for i in range(3)]

    def test_old_gamma_metadata_does_not_expire_fresh_orderbook_prices(self):
        data = self.events(NOW + timedelta(hours=3))
        for market in data[0]['markets']:
            market['updatedAt'] = '2020-01-01T00:00:00Z'
            market['bestAsk'] = 0
        prices = {m['id']: (.4, NOW) for m in data[0]['markets']}
        quotes, skipped = normalize_api(data, NOW, book_prices=prices)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual({q.observed_at for q in quotes}, {NOW})
        self.assertAlmostEqual(quotes[0].decimal_odds, 1/(.4+.05*.4*.6))
        # Gamma must never fill in a missing or expired current CLOB quote.
        prices.pop(data[0]['markets'][0]['id'])
        self.assertEqual(normalize_api(data, NOW, book_prices=prices), ([], 1))
        prices[data[0]['markets'][0]['id']] = (.4, NOW-timedelta(minutes=5))
        self.assertEqual(normalize_api(data, NOW, book_prices=prices), ([], 1))

    async def test_uses_cheapest_positive_size_ask_and_current_observation(self):
        calls = []
        def respond(request):
            calls.extend(json.loads(request.content))
            return httpx.Response(200, json=self.books())
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            prices = await fetch_book_prices(client, self.events())
        self.assertEqual({r['token_id'] for r in calls}, {'100','101','102'})
        self.assertEqual(len(prices), 3)
        self.assertTrue(all(p == .4 for p,t in prices.values()))
        self.assertTrue(all(datetime.now(timezone.utc)-t < timedelta(seconds=5) for p,t in prices.values()))

    async def test_missing_empty_duplicate_unexpected_and_cached_books(self):
        for mode in ('missing', 'empty', 'duplicate', 'unexpected', 'stale', 'http_error'):
            books = self.books()
            headers = {}
            if mode == 'missing': books.pop()
            if mode == 'empty': books[0]['asks'] = []
            if mode == 'duplicate': books.append(books[0])
            if mode == 'unexpected': books[0]['asset_id'] = '999'
            if mode == 'stale': headers['age'] = '301'
            transport = httpx.MockTransport(lambda r: httpx.Response(
                503 if mode == 'http_error' else 200, json=books, headers=headers))
            with self.subTest(mode=mode):
                async with httpx.AsyncClient(transport=transport) as client:
                    if mode in ('missing', 'empty'):
                        self.assertEqual(len(await fetch_book_prices(client,self.events())),2)
                    else:
                        with self.assertRaises((ValueError,httpx.HTTPError)):
                            await fetch_book_prices(client,self.events())

    async def test_orderbooks_batched_with_bounded_concurrency(self):
        data=self.events()
        active=peak=0
        async def respond(request):
            nonlocal active,peak
            import asyncio
            active+=1
            peak=max(peak,active)
            await asyncio.sleep(0)
            active-=1
            token=json.loads(request.content)[0]['token_id']
            return httpx.Response(200,json=[b for b in self.books() if b['asset_id']==token])
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch('backend.app.providers.polymarket.BOOK_BATCH_SIZE',1), patch(
                    'backend.app.providers.polymarket.MAX_BOOK_REQUESTS',2):
                prices=await fetch_book_prices(client,data)
        self.assertEqual(len(prices),3)
        self.assertEqual(peak,2)
