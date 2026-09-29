import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from backend.app import database as db
from backend.app.main import app
from backend.app.providers.polymarket import normalize_api, fetch_quotes
from backend.app.recommendations import get_recommendations
from backend.app.service import _insert_rows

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
                'backend.app.providers.polymarket.normalize_api', side_effect=lambda p: normalize_api(p, NOW)):
            quotes, _ = await fetch_quotes()
        self.assertEqual(len(quotes), 3)
        self.assertEqual(request.await_args_list[1].args[1], 'next')

    async def test_repeated_cursor_bad_payload_and_empty_feed_fail(self):
        for pages in [[{'events': FIXTURE, 'next_cursor': 'x'}, {'events': [], 'next_cursor': 'x'}],
                      [{'events': []}], [{'bad': []}], [{'events': FIXTURE, 'next_cursor': 'x'},
                      {'events': FIXTURE}]]:
            with patch('backend.app.providers.polymarket.request_payload', AsyncMock(side_effect=pages)), patch(
                    'backend.app.providers.polymarket.normalize_api', side_effect=lambda p: normalize_api(p, NOW)):
                with self.assertRaises(RuntimeError):
                    await fetch_quotes()


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.client = TestClient(app)
        self.clock = patch('backend.app.polymarket.utcnow', return_value=NOW)
        self.clock.start()
        self.quotes, _ = normalize_api(FIXTURE, NOW)

    def tearDown(self):
        self.clock.stop()
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def refresh(self, quotes):
        with patch('backend.app.polymarket.fetch_quotes', new=AsyncMock(return_value=(quotes, 0))):
            return self.client.post('/api/polymarket/refresh')

    def test_refresh_failure_preserves_prices_and_rate_limits(self):
        self.assertEqual(self.refresh(self.quotes).status_code, 200)
        self.assertEqual(self.refresh(self.quotes).status_code, 429)
        with db.database() as c:
            c.execute('UPDATE polymarket_sync SET last_attempt=NULL')
        with patch('backend.app.polymarket.fetch_quotes', new=AsyncMock(side_effect=RuntimeError('HTTP failed'))):
            self.assertEqual(self.client.post('/api/polymarket/refresh').status_code, 502)
        feed = self.client.get('/api/polymarket/odds').json()
        self.assertEqual(len(feed['quotes']), 3)
        self.assertEqual(feed['status']['error'], 'HTTP failed')
        self.assertEqual(feed['quotes'][0]['observed_at'], self.quotes[0].model_dump(mode='json')['observed_at'])

    def test_success_replaces_snapshot_and_shared_analysis_uses_polymarket(self):
        self.assertEqual(self.refresh(self.quotes).status_code, 200)
        q = self.quotes[0].model_copy(update={'decimal_odds': 2.4})
        with db.database() as c:
            c.execute('UPDATE polymarket_sync SET last_attempt=NULL')
        self.assertEqual(self.refresh([q]).status_code, 200)
        self.assertEqual(len(self.client.get('/api/polymarket/odds').json()['quotes']), 1)
        _insert_rows([('ref', q.league, q.kickoff.isoformat(), q.home_team, q.away_team, name,
                      2., 3.4, 4., 2.5, 1.9, 1.9, NOW.isoformat()) for name in ['Ref A', 'Ref B', 'Ref C']], source='live')
        with db.database() as c:
            c.execute('UPDATE odds SET captured_at=?', (NOW.isoformat(),))
        feed = get_recommendations(NOW)
        self.assertEqual(len(feed.recommendations), 1)
        self.assertEqual(feed.recommendations[0].bookmaker_id, 'polymarket')
        self.assertEqual(feed.recommendations[0].quote_source, 'polymarket:gamma-ask-after-fees')
        self.assertEqual(get_recommendations(NOW + timedelta(minutes=6)).recommendations, [])
        with db.database() as c:
            c.execute("DELETE FROM odds WHERE bookmaker='Ref C'")
        self.assertEqual(get_recommendations(NOW).recommendations, [])

