import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from backend.app import database as db
from backend.tests.legacy_main import app
from backend.app.providers.norsk_tipping import API_URL, fetch_quotes, normalize_api
from backend.app.recommendations import get_recommendations
from backend.app.service import _insert_rows

NOW = datetime(2026, 9, 28, 12, tzinfo=timezone.utc)
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/norsk_tipping_events.json').read_text())


class ParserTests(unittest.TestCase):
    def test_recorded_fulltime_prices_identity_and_timezone(self):
        quotes, skipped = normalize_api(FIXTURE, NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual([q.decimal_odds for q in quotes], [2.7, 3.15, 2.3])
        self.assertEqual([q.selection for q in quotes], ['Libertad Asuncion', 'Uavgjort', 'Club Olimpia'])
        self.assertEqual(quotes[0].kickoff.astimezone(timezone.utc).isoformat(), '2026-09-28T22:00:00+00:00')
        changed = copy.deepcopy(FIXTURE)
        changed['data'][0]['markets'][0]['selections'][0]['currentpriceup'] = '18'
        self.assertEqual(normalize_api(changed, NOW)[0][0].id, quotes[0].id)

    def test_closed_live_wrong_market_and_past_rejected(self):
        for field, value in [('is4inrunning', True), ('istradable', False), ('idfobolifestate', 'S'),
                             ('name', 'HUB 1. omgang'), ('idefmarkettype', '2'), ('idfoevent', '99.1'),
                             ('tsbetend', NOW.isoformat()), ('participantname_home', 'Wrong')]:
            with self.subTest(field=field):
                p = copy.deepcopy(FIXTURE); p['data'][0]['markets'][0][field] = value
                self.assertEqual(normalize_api(p, NOW)[0], [])
        for field, value in [('idfosporttype', 'BKB'), ('idfoeventtype', 'OUTRIGHT'), ('tsstart', NOW.isoformat()),
                             ('tsstart', '2026-09-29T00:00:00')]:
            p = copy.deepcopy(FIXTURE); p['data'][0][field] = value
            self.assertEqual(normalize_api(p, NOW)[0], [])

    def test_invalid_or_suspended_selection_invalidates_whole_market(self):
        for field, value in [('currentpricedown', '0'), ('currentpriceup', '-2'), ('currentpriceup', True),
                             ('currentpriceup', 'NaN'), ('idfobolifestate', 'S'), ('idfoselectionsuspensiontype', 'S'),
                             ('hadvalue', 'A'), ('idfomarket', '99.1')]:
            p = copy.deepcopy(FIXTURE); p['data'][0]['markets'][0]['selections'][0][field] = value
            self.assertEqual(normalize_api(p, NOW)[0], [])
        for p in ({}, {'errorType': 'CONTENT_NOT_FOUND', 'data': []}, {'data': [None]}):
            with self.assertRaises(ValueError):
                normalize_api(p, NOW)


class FetchTests(unittest.IsolatedAsyncioTestCase):
    async def fetch_responses(self, responses):
        calls = []
        def handler(request):
            self.assertEqual(str(request.url), API_URL)
            self.assertEqual(request.method, 'POST')
            self.assertNotIn('authorization', request.headers)
            self.assertNotIn('cookie', request.headers)
            body = json.loads(request.content)
            self.assertEqual(body['contentId']['type'], 'eventListBySportTypeDay')
            calls.append(body['contentId']['id'])
            response = responses[len(calls)-1] if len(calls) <= len(responses) else httpx.Response(200, json={'data': []})
            if isinstance(response, Exception): raise response
            return response
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch('backend.app.providers.norsk_tipping.httpx.AsyncClient', return_value=client), patch(
                'backend.app.providers.norsk_tipping.normalize_api', side_effect=lambda p: normalize_api(p, NOW)):
            result = await fetch_quotes()
        return result, calls

    async def test_pagination_and_second_day(self):
        first = copy.deepcopy(FIXTURE); first['data'].append({'idfoevent': '_TOKEN_'})
        result, calls = await self.fetch_responses([httpx.Response(200, json=first), httpx.Response(200, json={'data': []}),
                                                  httpx.Response(200, json={'data': []})])
        self.assertEqual(len(result[0]), 3)
        self.assertEqual(len(calls), 15)
        self.assertEqual(len({call.split('/')[1] for call in calls}), 14)
        self.assertIn('/1/35/D', calls[1])
        self.assertNotEqual(calls[0].split('/')[1], calls[2].split('/')[1])

    async def test_prices_beyond_tomorrow_are_included(self):
        responses = [httpx.Response(200, json={'data': []}) for _ in range(5)]
        result, calls = await self.fetch_responses(responses + [httpx.Response(200, json=FIXTURE)])
        self.assertEqual(len(result[0]), 3)
        dates = [datetime.strptime(call.split('/')[1], '%Y%m%d') for call in calls]
        self.assertEqual((dates[5] - dates[0]).days, 5)

    async def test_observed_missing_coupon_is_empty_only_on_first_page(self):
        def handler(request):
            content = json.loads(request.content)['contentId']
            return httpx.Response(200, json={'errorType': 'CONTENT_NOT_FOUND',
                'data': [content['type'], content['id'], 'ContentServiceImpl.get()']})
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch('backend.app.providers.norsk_tipping.httpx.AsyncClient', return_value=client):
            with self.assertRaisesRegex(RuntimeError, 'Ingen gyldige kommende HUB-priser'):
                await fetch_quotes()
        first = copy.deepcopy(FIXTURE); first['data'].append({'idfoevent': '_TOKEN_'})
        def later_handler(request):
            content = json.loads(request.content)['contentId']
            if content['id'].split('/')[2] == '0':
                return httpx.Response(200, json=first)
            return httpx.Response(200, json={'errorType': 'CONTENT_NOT_FOUND',
                'data': [content['type'], content['id'], 'ContentServiceImpl.get()']})
        client = httpx.AsyncClient(transport=httpx.MockTransport(later_handler))
        with patch('backend.app.providers.norsk_tipping.httpx.AsyncClient', return_value=client):
            with self.assertRaisesRegex(RuntimeError, 'komplett, gyldig uttrekk'):
                await fetch_quotes()

    async def test_failed_later_page_does_not_return_partial_success(self):
        first = copy.deepcopy(FIXTURE); first['data'].append({'idfoevent': '_TOKEN_'})
        for response in (httpx.Response(500), httpx.Response(200, text='<html>error</html>'),
                         httpx.Response(200, json=FIXTURE), httpx.ReadTimeout('timeout'),
                         httpx.Response(200, json={'errorType': 'CONTENT_NOT_FOUND', 'data': []})):
            with self.assertRaises(RuntimeError):
                await self.fetch_responses([httpx.Response(200, json=first), response])
        with self.assertRaises(RuntimeError):
            await self.fetch_responses([httpx.Response(200, json={'data': []}), httpx.Response(200, json={'data': []})])


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name); db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database(); self.client = TestClient(app)
        self.clock = patch('backend.app.norsk_tipping.utcnow', return_value=NOW); self.clock.start()
        self.quotes, _ = normalize_api(FIXTURE, NOW)

    def tearDown(self):
        self.clock.stop(); db.DATA_DIR, db.DATABASE_PATH = self.original; self.temp.cleanup()

    def refresh(self, quotes):
        with patch('backend.app.norsk_tipping.fetch_quotes', new=AsyncMock(return_value=(quotes, 0))):
            return self.client.post('/api/norsk_tipping/refresh')

    def test_refresh_error_preserves_prices_and_limits_retry(self):
        self.assertEqual(self.refresh(self.quotes).status_code, 200)
        self.assertEqual(self.refresh(self.quotes).status_code, 429)
        with db.database() as c: c.execute('UPDATE norsk_tipping_sync SET last_attempt=NULL')
        with patch('backend.app.norsk_tipping.fetch_quotes', new=AsyncMock(side_effect=RuntimeError('API failed'))):
            self.assertEqual(self.client.post('/api/norsk_tipping/refresh').status_code, 502)
        feed = self.client.get('/api/norsk_tipping/odds').json()
        self.assertEqual(len(feed['quotes']), 3)
        self.assertEqual(feed['status']['error'], 'API failed')
        self.assertEqual(feed['quotes'][0]['observed_at'], NOW.isoformat().replace('+00:00', 'Z'))

    def test_replace_and_shared_analysis_matching_and_freshness(self):
        self.refresh(self.quotes)
        q = self.quotes[0].model_copy(update={'decimal_odds': 2.4})
        with db.database() as c: c.execute('UPDATE norsk_tipping_sync SET last_attempt=NULL')
        self.assertEqual(self.refresh([q]).status_code, 200)
        self.assertEqual(len(self.client.get('/api/norsk_tipping/odds').json()['quotes']), 1)
        _insert_rows([('ref', q.league, q.kickoff.isoformat(), q.home_team, q.away_team, name,
                      2., 3.4, 4., 2.5, 1.9, 1.9, NOW.isoformat()) for name in ['Ref A', 'Ref B', 'Ref C']], source='live')
        with db.database() as c: c.execute('UPDATE odds SET captured_at=?', (NOW.isoformat(),))
        picks = get_recommendations(NOW).recommendations
        self.assertEqual(len(picks), 1)
        self.assertEqual((picks[0].bookmaker_id, picks[0].quote_source), ('norsk_tipping', 'norsk_tipping:public-api'))
        self.assertEqual(get_recommendations(NOW + timedelta(minutes=6)).recommendations, [])
        with db.database() as c: c.execute("DELETE FROM odds WHERE bookmaker='Ref C'")
        self.assertEqual(get_recommendations(NOW).recommendations, [])
