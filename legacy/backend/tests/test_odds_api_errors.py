import unittest
from unittest.mock import AsyncMock, patch

import httpx

from backend.app.providers import the_odds_api as provider


class OddsApiErrorTests(unittest.IsolatedAsyncioTestCase):
    async def fetch_response(self, response):
        client = AsyncMock()
        client.get.return_value = response
        with patch.object(provider, 'ODDS_API_KEY', 'private-test-key'), \
             patch.object(provider, '_configured_sports', return_value=['soccer_epl', 'soccer_spain_la_liga']), \
             patch.object(provider.httpx, 'AsyncClient') as factory:
            factory.return_value.__aenter__.return_value = client
            with self.assertRaises(RuntimeError) as raised:
                await provider.fetch_football_odds()
        self.assertEqual(client.get.await_count, 1)
        return str(raised.exception)

    async def test_empty_credits_are_logged_and_returned_without_secrets(self):
        response = httpx.Response(401, json={'error_code': 'OUT_OF_USAGE_CREDITS', 'message': 'private-test-key'})
        with self.assertLogs(provider.logger, level='WARNING') as logs:
            message = await self.fetch_response(response)
        self.assertIn('tom for API-credits', message)
        self.assertIn('Scan saved odds', message)
        self.assertIn(message, logs.output[0])
        self.assertNotIn('private-test-key', ''.join(logs.output) + message)

    async def test_invalid_key_is_not_reported_as_empty_credits(self):
        with self.assertNoLogs(provider.logger, level='WARNING'):
            message = await self.fetch_response(httpx.Response(401, json={'error_code': 'INVALID_KEY'}))
        self.assertNotIn('tom for', message)
        self.assertIn('INVALID_KEY', message)

    async def test_rate_limit_is_not_reported_as_empty_credits(self):
        with self.assertNoLogs(provider.logger, level='WARNING'):
            message = await self.fetch_response(httpx.Response(429, json={'error_code': 'EXCEEDED_FREQ_LIMIT'}))
        self.assertNotIn('tom for', message)
        self.assertIn('429', message)

    async def test_non_json_and_unexpected_json_errors_remain_readable(self):
        for response in (httpx.Response(502, text='Bad gateway'), httpx.Response(500, json=['Unexpected error'])):
            with self.assertNoLogs(provider.logger, level='WARNING'):
                message = await self.fetch_response(response)
            self.assertIn('Odds API error', message)
            self.assertNotIn('tom for', message)
