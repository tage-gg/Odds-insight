import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from fastapi import HTTPException

from backend.app import database as db
from backend.tests.legacy_main import app
from backend.tests.legacy_monitor import monitor
from backend.tests.legacy_monitor import Monitor
from backend.app.providers.reddice import ReddiceQuote
from backend.app.recommendations import get_recommendations


class DirectMarketsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.now = datetime.now(timezone.utc)

    def tearDown(self):
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def seed(self, book, prices=(2., 3.4, 4.), age=0, away='Away'):
        with db.database() as connection:
            for selection, price in zip(('Home', 'Uavgjort', away), prices):
                quote = ReddiceQuote(id=selection, event_id=book, league='Direct league', home_team='Home',
                    away_team=away, kickoff=self.now + timedelta(hours=2), market='1X2', selection=selection,
                    decimal_odds=price, observed_at=self.now - timedelta(seconds=age))
                connection.execute(f'INSERT OR REPLACE INTO {book}_quotes VALUES (?, ?)', (selection, quote.model_dump_json()))

    def seed_all(self):
        for book in ('marathonbet', 'betinasia', 'norsk_tipping'):
            self.seed(book)
        self.seed('reddice', (2.4, 3.4, 4.))

    def test_direct_only_edge_and_match_without_any_api_data(self):
        self.seed_all()
        with patch('backend.app.service.fetch_football_odds', AsyncMock(side_effect=AssertionError)) as api:
            feed = get_recommendations(self.now)
        api.assert_not_awaited()
        pick = next(p for p in feed.recommendations if p.bookmaker_id == 'reddice')
        self.assertAlmostEqual(pick.edge, (1/2)/(1/2+1/3.4+1/4)*2.4-1)
        self.assertTrue(pick.fixture_id.startswith('direct:'))
        self.assertEqual(pick.league, 'Direct league')
        self.assertEqual(feed.saved_fixtures, 1)
        self.assertEqual(feed.fixtures_checked, 1)
        self.assertEqual(feed.last_fetched_at, self.now.isoformat())

    def test_target_cannot_count_itself_as_third_reference(self):
        self.seed_all()
        with db.database() as connection:
            connection.execute('DELETE FROM betinasia_quotes')
        self.assertEqual(get_recommendations(self.now).recommendations, [])

    def test_incomplete_stale_or_different_matches_do_not_count(self):
        for fault in ('incomplete', 'stale', 'different'):
            with self.subTest(fault=fault):
                self.seed_all()
                if fault == 'incomplete':
                    with db.database() as connection:
                        connection.execute("DELETE FROM betinasia_quotes WHERE id='Away'")
                else:
                    self.seed('betinasia', age=300 if fault == 'stale' else 0,
                              away='Away U21' if fault == 'different' else 'Away')
                self.assertFalse(any(p.bookmaker_id == 'reddice' for p in get_recommendations(self.now).recommendations))

    def test_price_change_removal_and_reference_expiry(self):
        self.seed_all()
        self.seed('betinasia', age=240)
        pick = next(p for p in get_recommendations(self.now).recommendations if p.bookmaker_id == 'reddice')
        self.assertEqual(pick.expires_at, (self.now + timedelta(seconds=60)).isoformat())
        self.seed('reddice', (1.5, 3.4, 4.))
        self.assertFalse(any(p.bookmaker_id == 'reddice' for p in get_recommendations(self.now).recommendations))
        with db.database() as connection:
            connection.execute('DELETE FROM reddice_quotes')
        self.assertEqual(get_recommendations(self.now).recommendations, [])

    def test_monitor_routes_and_shutdown(self):
        with patch('backend.tests.legacy_monitor.betfair.stream.start'), patch('backend.tests.legacy_monitor.betfair.stream.stop', AsyncMock()), patch('backend.tests.legacy_monitor.reddice.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.betway.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.polymarket.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.pinnacle.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.marathonbet.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.betinasia.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.norsk_tipping.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.coolbet.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.coolbet.close_browser', AsyncMock()) as close_browser, \
             patch('backend.app.service.fetch_football_odds', AsyncMock(side_effect=AssertionError)) as api:
            with TestClient(app) as client:
                self.assertFalse(client.get('/api/monitor').json()['running'])
                self.assertTrue(client.post('/api/monitor/start').json()['running'])
                self.assertTrue(client.post('/api/monitor/start').json()['running'])
                self.assertFalse(client.post('/api/monitor/stop').json()['running'])
                self.assertTrue(client.post('/api/monitor/start').json()['running'])
            self.assertFalse(monitor.status()['running'])
            api.assert_not_awaited()
            close_browser.assert_awaited()

    def test_small_positive_edge_is_visible(self):
        self.seed_all()
        self.seed('reddice', (2.10, 3.4, 4.))
        pick = next(p for p in get_recommendations(self.now).recommendations if p.bookmaker_id == 'reddice')
        self.assertGreater(pick.edge, 0)
        self.assertLess(pick.edge, .03)


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def test_repeats_idempotently_isolates_failures_and_stops_without_api(self):
        monitor = Monitor()
        monitor.interval_seconds = .001
        called = asyncio.Event()
        count = 0

        async def refresh():
            nonlocal count
            count += 1
            if count >= 2:
                called.set()

        with patch('backend.tests.legacy_monitor.betfair.stream.start'), patch('backend.tests.legacy_monitor.betfair.stream.stop', AsyncMock()), patch('backend.tests.legacy_monitor.reddice.refresh', AsyncMock(side_effect=refresh)), \
             patch('backend.tests.legacy_monitor.betway.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.polymarket.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.pinnacle.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.marathonbet.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.betinasia.refresh', AsyncMock(side_effect=RuntimeError('private'))), \
             patch('backend.tests.legacy_monitor.norsk_tipping.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.coolbet.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.coolbet.close_browser', AsyncMock()) as close_browser, \
             patch('backend.app.service.fetch_football_odds', AsyncMock(side_effect=AssertionError)) as api:
            self.assertFalse(monitor.status()['running'])
            monitor.start()
            task = monitor.task
            monitor.start()
            self.assertIs(task, monitor.task)
            try:
                await asyncio.wait_for(called.wait(), timeout=1)
                async with asyncio.timeout(1):
                    while 'BLACK' not in monitor.errors:
                        await asyncio.sleep(.0001)
                self.assertIn('BLACK', monitor.errors)
                self.assertNotIn('private', str(monitor.status()))
            finally:
                await monitor.stop()
            self.assertFalse(monitor.status()['running'])
            self.assertFalse(monitor.refreshing)
            api.assert_not_awaited()
            close_browser.assert_awaited()


    async def test_cooldown_is_waiting_and_failures_include_safe_details(self):
        monitor = Monitor()
        with patch('backend.tests.legacy_monitor.betfair.stream.start'), patch('backend.tests.legacy_monitor.betfair.stream.stop', AsyncMock()), patch('backend.tests.legacy_monitor.reddice.refresh', AsyncMock(side_effect=HTTPException(429, 'Cooldown'))), \
             patch('backend.tests.legacy_monitor.betway.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.polymarket.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.pinnacle.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.marathonbet.refresh', AsyncMock(side_effect=HTTPException(409, 'Busy'))), \
             patch('backend.tests.legacy_monitor.betinasia.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.norsk_tipping.refresh', AsyncMock()), \
             patch('backend.tests.legacy_monitor.coolbet.refresh', AsyncMock(side_effect=HTTPException(502, 'Coolbet access blocked'))), \
             patch('backend.tests.legacy_monitor.coolbet.close_browser', AsyncMock()):
            monitor.start()
            try:
                async with asyncio.timeout(1):
                    while monitor.last_completed_at is None:
                        await asyncio.sleep(.001)
                status = monitor.status()
                self.assertEqual(set(status['waiting']), {'RedDice', 'Marathonbet'})
                self.assertEqual(status['errors'], {'Coolbet': 'Coolbet access blocked'})
                self.assertEqual(status['successful_sources'], ['BLACK', 'Norsk Tipping', 'Betway', 'Polymarket', 'Pinnacle'])
            finally:
                await monitor.stop()
