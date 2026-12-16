import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from pydantic import ValidationError
from backend.app import database as db
from backend.tests.legacy_main import app
from backend.app.providers.pinnacle import normalize_api, decimal_price, fetch_quotes, request_payload, MARKETS_URL, CONFIG_URL
from backend.app.providers.reddice import ReddiceQuote
from backend.app.recommendations import get_recommendations
from backend.app.bookmakers import BOOKMAKERS, reference_family, is_funded_bookmaker
from backend.app.target_quotes import TargetQuote
from backend.app.service import _insert_rows

NOW = datetime(2026, 9, 29, 12, tzinfo=timezone.utc)
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/pinnacle_soccer.json').read_text())


class ParserTests(unittest.TestCase):
    def test_recorded_market_and_american_conversion(self):
        quotes, skipped = normalize_api(**FIXTURE, now=NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual({q.selection for q in quotes}, {'Paderborn', 'Stuttgart', 'Uavgjort'})
        self.assertEqual(decimal_price(150), 2.5)
        self.assertEqual(decimal_price(-200), 1.5)
        self.assertEqual(quotes[0].kickoff.isoformat(), '2026-10-10T13:30:00+00:00')
        self.assertEqual(reference_family('Pinnacle Sports'), 'pinnacle')
        self.assertNotIn('pinnacle', BOOKMAKERS)
        self.assertFalse(is_funded_bookmaker('Pinnacle'))

    def test_ineligible_events(self):
        for field, value in [('isLive', True), ('units', 'Corners'), ('units', 'Bookings'),
                ('status', 'started'), ('parentId', 123), ('type', 'special'), ('hasMarkets', False),
                ('startTime', '2020-01-01T00:00:00Z'), ('participants', [])]:
            with self.subTest(field=field):
                data = copy.deepcopy(FIXTURE)
                data['matchups'][0][field] = value
                self.assertEqual(normalize_api(**data, now=NOW), ([], 1))

    def test_invalid_market_rejects_all_three_prices(self):
        for field, value in [('status', 'suspended'), ('isAlternate', True), ('period', 1),
                ('key', 's;1;m'), ('cutoffAt', '2020-01-01T00:00:00Z'), ('prices', [])]:
            data = copy.deepcopy(FIXTURE)
            market = next(m for m in data['markets'] if m['type'] == 'moneyline' and m['period'] == 0)
            market[field] = value
            self.assertEqual(normalize_api(**data, now=NOW), ([], 1))
        for value in (True, 0, 1.9, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                decimal_price(value)
        data = copy.deepcopy(FIXTURE)
        data['markets'].append(next(m for m in data['markets'] if m['type'] == 'moneyline' and m['period'] == 0))
        self.assertEqual(normalize_api(**data, now=NOW), ([], 1))
        with self.assertRaises(ValueError):
            normalize_api(**FIXTURE, now=NOW, observed_at=NOW - timedelta(minutes=30))


class FetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_regional_redirect_reports_destination_without_following(self):
        response = httpx.Response(301, headers={'Location': 'https://www.pinnacle.it/?private=value'},
                                  request=httpx.Request('GET', CONFIG_URL))
        error = httpx.HTTPStatusError('redirect', request=response.request, response=response)
        with patch('backend.app.providers.pinnacle.request_payload', AsyncMock(side_effect=error)) as request:
            with self.assertRaisesRegex(RuntimeError, r'konfigurasjonen til www\.pinnacle\.it \(HTTP 301\)') as caught:
                await fetch_quotes()
            self.assertNotIn('private', str(caught.exception))
            self.assertEqual(request.await_count, 1)

    async def test_network_timeout_and_http_errors_are_distinct(self):
        response = httpx.Response(403, request=httpx.Request('GET', MARKETS_URL))
        for error, message in [
            (httpx.ConnectError('network'), 'nettverk og DNS'),
            (httpx.ReadTimeout('timeout'), 'brukte for lang tid'),
            (httpx.HTTPStatusError('denied', request=response.request, response=response), 'gjestefeeden \\(HTTP 403\\)')]:
            with self.subTest(message=message), patch('backend.app.providers.pinnacle.request_payload', AsyncMock(side_effect=error)):
                with self.assertRaisesRegex(RuntimeError, message):
                    await fetch_quotes()

    async def test_fetch_and_failed_second_response(self):
        for fail in (False, True):
            responses = [({'api': {'haywire': {'apiKey': 'public-test'}}}, NOW),
                         (FIXTURE['matchups'], NOW),
                         httpx.ConnectError('network') if fail else (FIXTURE['markets'], NOW)]
            with patch('backend.app.providers.pinnacle.request_payload', AsyncMock(side_effect=responses)), patch(
                    'backend.app.providers.pinnacle.normalize_api', side_effect=lambda a,b,**k: normalize_api(a,b,now=NOW,**k)):
                if fail:
                    with self.assertRaises(RuntimeError):
                        await fetch_quotes()
                else:
                    self.assertEqual(len((await fetch_quotes())[0]), 3)

    async def test_old_cached_response_is_rejected(self):
        transport = httpx.MockTransport(lambda r: httpx.Response(200, json=[], headers={'Age': '1801'}))
        async with httpx.AsyncClient(transport=transport) as client:
            with self.assertRaises(ValueError):
                await request_payload(client, MARKETS_URL)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.client = TestClient(app)

    def tearDown(self):
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def seed(self, book, prices=(2., 3.4, 4.), age=0, away='Away'):
        quotes = [ReddiceQuote(id=side, event_id=book, league='League', home_team='Home', away_team=away,
                  kickoff=NOW + timedelta(hours=2), market='1X2', selection=side, decimal_odds=price,
                  observed_at=NOW - timedelta(seconds=age)) for side,price in zip(('Home','Uavgjort',away),prices)]
        with db.database() as c:
            c.execute(f'DELETE FROM {book}_quotes')
            c.executemany(f'INSERT INTO {book}_quotes VALUES (?, ?)', [(q.id,q.model_dump_json()) for q in quotes])
        return quotes

    def base(self):
        self.seed('reddice', (2.4, 3.4, 4.))
        self.seed('betway')
        self.seed('marathonbet')

    def test_pinnacle_is_third_reference_and_never_a_target(self):
        self.base()
        self.assertEqual(get_recommendations(NOW).recommendations, [])
        self.seed('pinnacle')
        feed = get_recommendations(NOW)
        pick = next(p for p in feed.recommendations if p.bookmaker_id == 'reddice')
        self.assertAlmostEqual(pick.edge, (1/2)/(1/2+1/3.4+1/4)*2.4-1)
        self.assertFalse(any(p.bookmaker_id == 'pinnacle' for p in feed.recommendations))
        self.assertTrue(next(b for b in feed.bookmakers if b['id']=='pinnacle')['reference_only'])
        # Even very attractive Pinnacle prices cannot become target quotes.
        self.seed('pinnacle', (2.4, 3.4, 4.))
        self.assertFalse(any(p.bookmaker_id == 'pinnacle' for p in get_recommendations(NOW).recommendations))
        with self.assertRaises(ValidationError):
            TargetQuote(bookmaker_id='pinnacle', fixture_id='x', home_team='Home', away_team='Away',
                        kickoff=NOW+timedelta(hours=2), market='h2h', outcome='home', decimal_odds=2.4,
                        observed_at=NOW, source_reference='manual')

    def test_incomplete_stale_mismatched_and_future_references_are_excluded(self):
        self.base()
        for age,away in [(1800,'Away'),(-1,'Away'),(0,'Other')]:
            self.seed('pinnacle',age=age,away=away)
            self.assertEqual(get_recommendations(NOW).recommendations, [])
        self.seed('pinnacle')
        with db.database() as c:
            c.execute("DELETE FROM pinnacle_quotes WHERE id='Uavgjort'")
        self.assertEqual(get_recommendations(NOW).recommendations, [])

    def test_reference_expiry_and_cached_pinnacle_not_double_counted(self):
        self.base()
        self.seed('pinnacle', age=1740)
        pick = next(p for p in get_recommendations(NOW).recommendations if p.bookmaker_id=='reddice')
        self.assertEqual(pick.expires_at, (NOW+timedelta(seconds=60)).isoformat())
        _insert_rows([('ref','League',(NOW+timedelta(hours=2)).isoformat(),'Home','Away','Pinnacle Sports',
                       2.,3.4,4.,2.5,1.9,1.9,NOW.isoformat())], source='live')
        with db.database() as c:
            c.execute('UPDATE odds SET captured_at=?',(NOW.isoformat(),))
            c.execute('DELETE FROM marathonbet_quotes')
        self.assertEqual(get_recommendations(NOW).recommendations, [])

    def test_refresh_atomic_replace_failure_and_cooldown(self):
        quotes,_ = normalize_api(**FIXTURE, now=NOW)
        with patch('backend.app.pinnacle.utcnow',return_value=NOW), patch(
                'backend.app.pinnacle.fetch_quotes',AsyncMock(return_value=(quotes,0))):
            self.assertEqual(self.client.post('/api/pinnacle/refresh').status_code,200)
            self.assertEqual(self.client.post('/api/pinnacle/refresh').status_code,429)
        with db.database() as c:
            c.execute('UPDATE pinnacle_sync SET last_attempt=NULL')
        with patch('backend.app.pinnacle.fetch_quotes',AsyncMock(side_effect=RuntimeError('Feed unavailable'))):
            self.assertEqual(self.client.post('/api/pinnacle/refresh').status_code,502)
        feed=self.client.get('/api/pinnacle/odds').json()
        self.assertEqual(len(feed['quotes']),3)
        self.assertTrue(feed['reference_only'])
        self.assertEqual(feed['status']['error'],'Feed unavailable')
        self.assertEqual(feed['quotes'][0]['observed_at'],quotes[0].model_dump(mode='json')['observed_at'])
        with db.database() as c:
            c.execute('UPDATE pinnacle_sync SET last_attempt=NULL')
        with patch('backend.app.pinnacle.fetch_quotes',AsyncMock(return_value=(quotes[:1],0))):
            self.assertEqual(self.client.post('/api/pinnacle/refresh').status_code,200)
        self.assertEqual(len(self.client.get('/api/pinnacle/odds').json()['quotes']),1)
