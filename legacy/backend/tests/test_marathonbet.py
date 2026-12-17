import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from backend.app import database as db
from backend.tests.legacy_main import app
from backend.app.providers.marathonbet import normalize_api, fetch_quotes, request_payload, tournament_ids
from backend.app.recommendations import get_recommendations
from backend.app.service import _insert_rows

NOW = datetime(2026, 9, 26, 19, tzinfo=timezone.utc)
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/marathonbet_top_events.json').read_text())


class ParserTests(unittest.TestCase):
    def test_recorded_response_fractional_conversion_and_selection_mapping(self):
        quotes, skipped = normalize_api(FIXTURE, NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual([(q.selection, q.decimal_odds) for q in quotes], [('Denmark', 1.47), ('Uavgjort', 4.7), ('Wales', 7.2)])
        self.assertEqual(quotes[0].kickoff.isoformat(), '2026-09-27T16:00:00+00:00')
        changed = copy.deepcopy(FIXTURE)
        market = changed['items'][0]['events'][0]['markets']['3440830412']
        market['selections']['7794997756']['coeff']['price']['n'] = 50
        updated, _ = normalize_api(changed, NOW)
        self.assertEqual(updated[0].id, quotes[0].id)
        self.assertEqual(updated[0].decimal_odds, 1.5)

    def test_live_past_unknown_sport_and_wrong_market_rejected(self):
        for field, value in [('live', True), ('displayTime', 1), ('outrightFlagOnly', True), ('sportCode', 'Tennis')]:
            data = copy.deepcopy(FIXTURE)
            data['items'][0]['events'][0][field] = value
            self.assertEqual(normalize_api(data, NOW)[0], [])
        for field, value in [('state', 'SUSPENDED'), ('model', 'HALF_R'), ('electedType', 'Double_Chance')]:
            data = copy.deepcopy(FIXTURE)
            data['items'][0]['events'][0]['markets']['3440830412'][field] = value
            self.assertEqual(normalize_api(data, NOW)[0], [])

    def test_bad_or_missing_price_invalidates_entire_market(self):
        for price in ({'n': 1, 'd': 0}, {'n': -1, 'd': 2}, {'n': True, 'd': 2}, {'n': 99999, 'd': 1}, None):
            data = copy.deepcopy(FIXTURE)
            data['items'][0]['events'][0]['markets']['3440830412']['selections']['7794997756']['coeff']['price'] = price
            self.assertEqual(normalize_api(data, NOW)[0], [])
        data = copy.deepcopy(FIXTURE)
        del data['items'][0]['events'][0]['markets']['3440830412']['selections']['7794997756']
        self.assertEqual(normalize_api(data, NOW)[0], [])
        with self.assertRaises(ValueError):
            normalize_api({'error': 'blocked'}, NOW)


class FetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_fetch_success_and_empty_or_invalid_response(self):
        directory = {'items': [{'sportItemType': 'SportItemTournament', 'sportCode': 'Football', 'treeId': 11}]}
        league = {'treeId': 11, 'sportCode': 'Football', 'prematchEvents': FIXTURE['items'][0]['events']}
        with patch('backend.app.providers.marathonbet.request_payload', new=AsyncMock(side_effect=[directory, league])), patch(
                'backend.app.providers.marathonbet.normalize_api', side_effect=lambda p: normalize_api(p, NOW)):
            self.assertEqual(len((await fetch_quotes())[0]), 3)
        for payload in ({'items': []}, {'error': 'unknown'}):
            with patch('backend.app.providers.marathonbet.request_payload', new=AsyncMock(return_value=payload)):
                with self.assertRaises(RuntimeError):
                    await fetch_quotes()

    async def test_directory_traversal_deduplication_and_later_failure(self):
        tournament = {'sportCode': 'Football', 'treeId': 11}
        directory = {'items': [dict(tournament, sportItemType='SportItemTournament'),
            {'sportCode': 'Football', 'sportItemType': 'ContainerTournaments',
             'tournaments': [tournament, dict(tournament, treeId=12)]}]}
        self.assertEqual(tournament_ids(directory), [11, 12])
        league = {'treeId': 11, 'sportCode': 'Football', 'prematchEvents': FIXTURE['items'][0]['events']}
        with patch('backend.app.providers.marathonbet.request_payload', new=AsyncMock(
                side_effect=[directory, league, RuntimeError('Failed second league')])), patch(
                'backend.app.providers.marathonbet.normalize_api', side_effect=lambda p: normalize_api(p, NOW)):
            with self.assertRaises(RuntimeError):
                await fetch_quotes()

    async def test_recorded_tournament_response(self):
        league = json.loads((Path(__file__).parent / 'fixtures/marathonbet_tournament.json').read_text())
        directory = {'items': [{'sportItemType': 'SportItemTournament',
                               'sportCode': 'Football', 'treeId': league['treeId']}]}
        with patch('backend.app.providers.marathonbet.request_payload', new=AsyncMock(side_effect=[directory, league])), patch(
                'backend.app.providers.marathonbet.normalize_api', side_effect=lambda p: normalize_api(p, NOW)):
            quotes, skipped = await fetch_quotes()
        self.assertEqual((len(quotes), skipped), (6, 0))
        self.assertEqual({q.market for q in quotes}, {'1X2'})

    async def test_transport_failure_and_invalid_json(self):
        for status, body in [(22, b''), (28, b''), (0, b'<html>blocked</html>')]:
            process = AsyncMock()
            process.returncode = status
            process.communicate.return_value = (body, b'')
            with patch('asyncio.create_subprocess_exec', return_value=process), patch('asyncio.sleep', new=AsyncMock()):
                with self.assertRaises(RuntimeError):
                    await request_payload()

    async def test_transient_gateway_error_is_retried(self):
        for code in (22, 56):
            failed, success = AsyncMock(), AsyncMock()
            failed.returncode = code
            failed.communicate.return_value = (b'', b'curl: requested URL returned error: 502')
            success.returncode = 0
            success.communicate.return_value = (b'{"items": []}', b'')
            with patch('asyncio.create_subprocess_exec', side_effect=[failed, success]) as spawn, \
                    patch('asyncio.sleep', new=AsyncMock()):
                self.assertEqual(await request_payload(), {'items': []})
                self.assertEqual(spawn.call_count, 2)

    async def test_retries_are_bounded_and_access_denied_is_not_retried(self):
        for status, attempts in (('502', 3), ('403', 1)):
            process = AsyncMock()
            process.returncode = 22
            process.communicate.return_value = (b'', f'curl: requested URL returned error: {status}'.encode())
            with patch('asyncio.create_subprocess_exec', return_value=process) as spawn, \
                    patch('asyncio.sleep', new=AsyncMock()):
                with self.assertRaisesRegex(RuntimeError, f'HTTP {status}'):
                    await request_payload()
                self.assertEqual(spawn.call_count, attempts)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.client = TestClient(app)
        self.clock = patch('backend.app.marathonbet.utcnow', return_value=NOW)
        self.clock.start()
        self.quotes, _ = normalize_api(FIXTURE, NOW)

    def tearDown(self):
        self.clock.stop()
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def refresh(self, quotes):
        with patch('backend.app.marathonbet.fetch_quotes', new=AsyncMock(return_value=(quotes, 0))):
            return self.client.post('/api/marathonbet/refresh')

    def test_refresh_failure_preserves_prices_and_rate_limits(self):
        self.assertEqual(self.refresh(self.quotes).status_code, 200)
        self.assertEqual(self.refresh(self.quotes).status_code, 429)
        with db.database() as c:
            c.execute('UPDATE marathonbet_sync SET last_attempt=NULL')
        with patch('backend.app.marathonbet.fetch_quotes', new=AsyncMock(side_effect=RuntimeError('HTTP failed'))):
            self.assertEqual(self.client.post('/api/marathonbet/refresh').status_code, 502)
        feed = self.client.get('/api/marathonbet/odds').json()
        self.assertEqual(len(feed['quotes']), 3)
        self.assertEqual(feed['status']['error'], 'HTTP failed')
        self.assertEqual(feed['quotes'][0]['observed_at'], self.quotes[0].model_dump(mode='json')['observed_at'])

    def test_success_replaces_snapshot_and_shared_analysis_uses_marathon(self):
        self.assertEqual(self.refresh(self.quotes).status_code, 200)
        q = self.quotes[0].model_copy(update={'decimal_odds': 2.4})
        with db.database() as c:
            c.execute('UPDATE marathonbet_sync SET last_attempt=NULL')
        self.assertEqual(self.refresh([q]).status_code, 200)
        self.assertEqual(len(self.client.get('/api/marathonbet/odds').json()['quotes']), 1)
        _insert_rows([('ref', q.league, q.kickoff.isoformat(), q.home_team, q.away_team, name,
                      2., 3.4, 4., 2.5, 1.9, 1.9, NOW.isoformat()) for name in ['Ref A', 'Ref B', 'Ref C']], source='live')
        with db.database() as c:
            c.execute('UPDATE odds SET captured_at=?', (NOW.isoformat(),))
        feed = get_recommendations(NOW)
        self.assertEqual(len(feed.recommendations), 1)
        self.assertEqual(feed.recommendations[0].bookmaker_id, 'marathonbet')
        self.assertEqual(feed.recommendations[0].quote_source, 'marathonbet:public-api')
        self.assertEqual(get_recommendations(NOW + timedelta(minutes=6)).recommendations, [])
        with db.database() as c:
            c.execute("DELETE FROM odds WHERE bookmaker='Ref C'")
        self.assertEqual(get_recommendations(NOW).recommendations, [])
