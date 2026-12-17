import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from backend.app.providers.coolbet_browser import CoolbetBrowser, BrowserAccessError


class BrowserCollectorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.data = json.loads(Path('backend/tests/fixtures/coolbet_football.json').read_text())
        now = datetime.now(timezone.utc)
        for cat in self.data['categories']['categories']:
            event = cat['matches'][0]
            event['match_start'] = (now + timedelta(hours=2)).isoformat()
            event['betting_end'] = event['match_start']
            event['betting_start'] = (now - timedelta(hours=1)).isoformat()
        self.page = MagicMock()
        self.page.url = 'https://www.coolbet.com/en/sports/football'
        self.page.is_closed.return_value = False
        self.page.goto = AsyncMock(return_value=MagicMock(status=200))
        self.page.locator.return_value.count = AsyncMock(return_value=0)
        self.page.evaluate = AsyncMock(side_effect=self.response)
        self.context = MagicMock()
        self.context.new_page = AsyncMock(return_value=self.page)
        self.browser = MagicMock()
        self.browser.new_context = AsyncMock(return_value=self.context)
        self.browser.is_connected.return_value = True
        self.browser.close = AsyncMock()
        self.driver = MagicMock()
        self.driver.chromium.launch = AsyncMock(return_value=self.browser)
        self.driver.stop = AsyncMock()
        self.manager = MagicMock()
        self.manager.start = AsyncMock(return_value=self.driver)
        self.patcher = patch('playwright.async_api.async_playwright', return_value=self.manager)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.collector = CoolbetBrowser()

    async def asyncTearDown(self):
        await self.collector.close()

    async def response(self, script, args):
        self.assertTrue(args['url'].startswith('https://www.coolbet.com/s/'))
        if args['body'] is None:
            self.assertIn('categoryId=62', args['url'])
            return {'status': 200, 'data': self.data['categories']}
        expected = [[c['matches'][0]['markets'][0]['id']] for c in self.data['categories']['categories']]
        self.assertEqual(args['body'], {'marketIds': expected})
        return {'status': 200, 'data': self.data['prices']}

    async def test_automatic_launch_reuse_and_close(self):
        first, observed, skipped = await self.collector.fetch()
        second, later, _ = await self.collector.fetch()
        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 2)
        self.assertEqual(skipped, 0)
        self.assertGreaterEqual(later, observed)
        self.driver.chromium.launch.assert_awaited_once_with(
            headless=True, channel='chromium', chromium_sandbox=True, timeout=30000)
        self.page.goto.assert_awaited_once()
        self.assertEqual(self.page.evaluate.await_count, 4)
        self.context.add_cookies.assert_not_called()
        await self.collector.close()
        self.browser.close.assert_awaited_once()
        self.driver.stop.assert_awaited_once()
        self.assertIsNone(self.collector.page)

    async def test_blocked_navigation_closes_without_api_calls(self):
        self.page.goto.return_value.status = 403
        with self.assertRaisesRegex(BrowserAccessError, 'HTTP 403'):
            await self.collector.fetch()
        self.page.evaluate.assert_not_awaited()
        self.browser.close.assert_awaited_once()

    async def test_challenge_page_is_not_success_even_with_http_200(self):
        self.page.locator.return_value.count.return_value = 1
        with self.assertRaisesRegex(BrowserAccessError, 'tilgangskontroll'):
            await self.collector.fetch()
        self.page.evaluate.assert_not_awaited()

    async def test_failed_prices_reject_whole_snapshot_and_restart_next_time(self):
        self.page.evaluate.side_effect = [
            {'status': 200, 'data': self.data['categories']}, {'status': 403, 'data': None}]
        with self.assertRaisesRegex(BrowserAccessError, 'HTTP 403'):
            await self.collector.fetch()
        self.assertIsNone(self.collector.browser)
        self.page.evaluate.side_effect = self.response
        matches, _, _ = await self.collector.fetch()
        self.assertEqual(len(matches), 2)
        self.assertEqual(self.driver.chromium.launch.await_count, 2)

    async def test_missing_prices_and_non_json_never_become_empty_snapshot(self):
        self.page.evaluate.side_effect = [
            {'status': 200, 'data': self.data['categories']}, {'status': 200, 'data': {}}]
        with self.assertRaisesRegex(RuntimeError, 'ufullstendige'):
            await self.collector.fetch()
        self.page.evaluate.side_effect = None
        self.page.evaluate.return_value = {'status': 200, 'data': None}
        with self.assertRaisesRegex(BrowserAccessError, 'tilgangsside'):
            await self.collector.fetch()

    async def test_cancellation_closes_browser_and_driver(self):
        waiting = asyncio.Event()
        async def wait(*args):
            waiting.set()
            await asyncio.Future()
        self.page.evaluate.side_effect = wait
        task = asyncio.create_task(self.collector.fetch())
        await asyncio.wait_for(waiting.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.browser.close.assert_awaited_once()
        self.driver.stop.assert_awaited_once()

    async def test_unexpected_browser_errors_are_sanitized(self):
        self.page.evaluate.side_effect = Exception('private-cookie-value')
        with self.assertRaises(RuntimeError) as error:
            await self.collector.fetch()
        self.assertNotIn('private-cookie-value', str(error.exception))

    async def test_redirect_does_not_receive_sports_requests(self):
        self.page.url = 'https://example.com/'
        with self.assertRaisesRegex(BrowserAccessError, 'omdirigert'):
            await self.collector.fetch()
        self.page.evaluate.assert_not_awaited()
