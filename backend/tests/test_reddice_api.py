import copy
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from backend.app.providers.reddice import API_URL, fetch_quotes, normalize_api

NOW = datetime(2026, 9, 26, 19, tzinfo=timezone.utc)
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/reddice_top_events.json').read_text())
LEAGUE_FIXTURE = json.loads((Path(__file__).parent / 'fixtures/reddice_events.json').read_text())


class ApiParserTests(unittest.TestCase):
    def test_recorded_response_joins_ids_and_preserves_exact_price_and_utc(self):
        quotes, skipped = normalize_api(FIXTURE, NOW)
        self.assertEqual((len(quotes), skipped), (6, 0))
        q = quotes[0]
        self.assertEqual((q.home_team, q.away_team, q.selection), ('Tyskland', 'Greece', 'Tyskland'))
        self.assertEqual(q.decimal_odds, 1.4167)
        self.assertEqual(q.kickoff.isoformat(), '2026-09-27T18:45:00+00:00')
        changed = copy.deepcopy(FIXTURE)
        changed['odds'][0]['price'] = 1.5
        self.assertEqual(normalize_api(changed, NOW)[0][0].id, q.id)

    def test_live_started_unknown_sport_and_ambiguous_teams_are_excluded(self):
        for field, value in [('status', 1), ('status', 99), ('startDate', '2026-09-26T18:00:00Z'),
                             ('startDate', '2026-09-27T18:45:00'), ('sportId', 999),
                             ('competitorIds', [46202, 46202]), ('isParlay', True)]:
            with self.subTest(field=field, value=value):
                data = copy.deepcopy(FIXTURE)
                data['events'][0][field] = value
                self.assertEqual(len(normalize_api(data, NOW)[0]), 3)

    def test_suspended_missing_mismatched_and_invalid_odds_exclude_whole_market(self):
        for field, value in [('oddStatus', 1), ('price', 0), ('price', float('nan')),
                             ('price', True), ('competitorId', 999), ('typeId', 99)]:
            data = copy.deepcopy(FIXTURE)
            data['odds'][0][field] = value
            self.assertEqual(len(normalize_api(data, NOW)[0]), 3)
        data = copy.deepcopy(FIXTURE)
        data['odds'].pop(0)
        self.assertEqual(len(normalize_api(data, NOW)[0]), 3)
        data = copy.deepcopy(FIXTURE)
        data['markets'][0]['sportMarketId'] = 999
        self.assertEqual(len(normalize_api(data, NOW)[0]), 3)

    def test_unknown_schema_and_duplicate_ids_rejected(self):
        for data in ({}, [], {'events': []}):
            with self.assertRaises(ValueError):
                normalize_api(data, NOW)
        data = copy.deepcopy(FIXTURE)
        data['odds'].append(data['odds'][0])
        with self.assertRaises(ValueError):
            normalize_api(data, NOW)


class ApiFetchTests(unittest.IsolatedAsyncioTestCase):
    async def fetch_response(self, response):
        def handle(request):
            self.assertEqual(str(request.url).split('?')[0], API_URL)
            self.assertEqual(request.url.path, '/api/widget/GetEvents')
            self.assertEqual(request.url.params['integration'], 'reddice')
            self.assertEqual(request.url.params['sportId'], '66')
            self.assertEqual(request.url.params['timePeriod'], '0')
            self.assertNotIn('eventCount', request.url.params)
            self.assertNotIn('champId', request.url.params)
            self.assertNotIn('authorization', request.headers)
            self.assertNotIn('cookie', request.headers)
            if isinstance(response, Exception):
                raise response
            return response
        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        real_normalize = normalize_api
        with patch('backend.app.providers.reddice.httpx.AsyncClient', return_value=client), patch(
                'backend.app.providers.reddice.normalize_api', side_effect=lambda payload: real_normalize(payload, NOW)):
            return await fetch_quotes()

    async def test_success(self):
        quotes, skipped = await self.fetch_response(httpx.Response(200, json=FIXTURE))
        self.assertEqual((len(quotes), skipped), (6, 0))

    async def test_recorded_overview_fetches_more_than_24_prices_across_leagues(self):
        quotes, skipped = await self.fetch_response(httpx.Response(200, json=LEAGUE_FIXTURE))
        self.assertEqual((len(quotes), skipped), (36, 0))
        self.assertEqual(len({q.league for q in quotes}), 12)
        self.assertEqual(len({q.event_id for q in quotes}), 12)
        self.assertEqual({q.market for q in quotes}, {'1X2'})
        self.assertEqual(len({q.id for q in quotes}), len(quotes))

    async def test_unexpected_pagination_does_not_silently_import_only_first_page(self):
        with self.assertRaises(RuntimeError):
            await self.fetch_response(httpx.Response(200, json={**LEAGUE_FIXTURE, 'pageCount': 2}))

    async def test_http_timeout_invalid_json_schema_and_empty_responses(self):
        empty = {key: [] for key in FIXTURE}
        for response in (httpx.Response(403), httpx.Response(429), httpx.Response(500),
                         httpx.Response(200, text='<html>error</html>'), httpx.Response(200, json={}),
                         httpx.Response(200, json=empty), httpx.ReadTimeout('timeout')):
            with self.assertRaises(RuntimeError):
                await self.fetch_response(response)
