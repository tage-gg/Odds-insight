"""Observed offer format plus synthetic upcoming-event metadata; no live credentials."""
import copy
import json
import os
import ssl
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from backend.app import database as db
from backend.tests.legacy_main import app
from backend.app.providers.betinasia import (PriceStream, collect, fetch_quotes,
                                            save_session_token, session_token, token_from_websocket)
from backend.app.recommendations import get_recommendations
from backend.app.service import _insert_rows

NOW = datetime(2026, 9, 26, 19, tzinfo=timezone.utc)
ID = '2026-09-26,375,432'
# User-provided full-time offer, copied without the UI timestamp.
OFFER = ['offers_hcap', [64092, 'fb', ID], {'ah': [1, [['a', 2.12], ['h', 1.842]]],
         'wdw': [None, [['a', 2.512], ['d', 3.111], ['h', 3.34]]]}]


def event(now=NOW):
    # Synthetic metadata: the actual event accompanying OFFER has not been supplied.
    return ['event', ['fb', ID], dict(event_type='normal', start_ts=(now + timedelta(days=1)).isoformat(),
             competition_id=64092, competition_name='Test league', home='Home', away='Away', ir_status=None)]


def state():
    s = PriceStream()
    s.apply([event(), copy.deepcopy(OFFER)], NOW)
    return s


class ParserTests(unittest.TestCase):
    def test_observed_offer_maps_hda_without_relying_on_array_order(self):
        s = state()
        quotes, skipped = s.quotes(s.watch_list(NOW), NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual([(q.selection, q.decimal_odds) for q in quotes], [('Home', 3.34), ('Uavgjort', 3.111), ('Away', 2.512)])
        self.assertEqual(quotes[0].observed_at, NOW)
        changed = copy.deepcopy(OFFER)
        changed[2]['wdw'][1][2][1] = 3.4
        s.apply([changed], NOW)
        self.assertEqual(s.quotes(s.watch_list(NOW), NOW)[0][0].id, quotes[0].id)

    def test_missing_metadata_halftime_live_and_past_are_not_accepted(self):
        s = PriceStream(); s.apply([OFFER], NOW)
        self.assertEqual(s.quotes([[64092, 'fb', ID]], NOW)[0], [])
        for key, value in [('ir_status', {'time': ['2h', 10]}), ('start_ts', NOW.isoformat()), ('event_type', 'outright')]:
            e = event(); e[2][key] = value
            s = PriceStream(); s.apply([e, OFFER], NOW)
            self.assertEqual(s.quotes([[64092, 'fb', ID]], NOW)[0], [])
        half = copy.deepcopy(OFFER); half[1][1] = 'fb_ht'
        s = PriceStream(); s.apply([event(), half], NOW)
        self.assertEqual(s.quotes([[64092, 'fb', ID]], NOW)[0], [])

    def test_partial_deltas_and_explicit_removal(self):
        s = state(); selected = s.watch_list(NOW)
        s.apply([['offers_hcap', [64092, 'fb', ID], {'ah': None}]], NOW)
        self.assertEqual(len(s.quotes(selected, NOW)[0]), 3)
        s.apply([['offers_hcap', [64092, 'fb', ID], {'wdw': None}]], NOW)
        self.assertEqual(s.quotes(selected, NOW)[0], [])
        s = state(); s.apply([['event', ['fb', ID], None]], NOW)
        self.assertEqual(s.quotes(selected, NOW)[0], [])
        s = state(); e = event(); e[2]['ir_status'] = {'time': ['1h', 1]}; s.apply([e], NOW)
        self.assertEqual(s.quotes(selected, NOW)[0], [])

    def test_mismatched_competition_stale_and_invalid_prices(self):
        for price in [None, 0.9, float('nan'), True, 1001]:
            offer = copy.deepcopy(OFFER); offer[2]['wdw'][1][0][1] = price
            s = PriceStream(); s.apply([event(), offer], NOW)
            self.assertEqual(s.quotes(s.watch_list(NOW), NOW)[0], [])
        s = state()
        self.assertEqual(s.quotes(s.watch_list(NOW), NOW + timedelta(minutes=6))[0], [])
        changed = copy.deepcopy(OFFER); changed[1][0] = 999
        s.apply([changed], NOW)
        self.assertEqual(s.quotes(s.watch_list(NOW), NOW)[0], [])

    def test_account_frames_are_not_retained_and_all_upcoming_events_are_selected(self):
        s = state(); s.apply([['api', {'data': [['pmm', {'username': 'secret'}], ['balance', 100]]}]], NOW)
        self.assertNotIn('secret', str(vars(s)))
        for i in range(60):
            e = event(); e[1][1] = f'test-{i}'; s.apply([e], NOW)
        self.assertEqual(len(s.watch_list(NOW)), 61)


class ConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token_dir = tempfile.TemporaryDirectory()
        self.token_path_patch = patch('backend.app.providers.betinasia.TOKEN_FILE',
                                      Path(self.token_dir.name) / 'session_token')
        self.token_path_patch.start()
        self.env_file = Path(self.token_dir.name) / '.env'
        env_patch = patch('backend.app.providers.betinasia.ENV_PATH', self.env_file)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.addCleanup(self.token_path_patch.stop)
        self.addCleanup(self.token_dir.cleanup)

    async def test_mock_stream_sync_subscription_and_complete_response(self):
        socket = AsyncMock()
        socket.recv.side_effect = [json.dumps([event(datetime.now(timezone.utc)), ['synced']]), json.dumps([OFFER, ['ok']])]
        quotes, skipped = await collect(socket)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual(json.loads(socket.send.call_args.args[0]), ['watch_hcaps', [[64092, 'fb', ID]]])

    async def test_multiple_batches_cover_more_than_50_events_and_leagues(self):
        events, offers = [], []
        for i in range(123):
            e = event(datetime.now(timezone.utc)); e[1][1] = f'event-{i:03d}'
            e[2]['competition_name'] = f'League {i % 10}'
            offer = copy.deepcopy(OFFER); offer[1][2] = e[1][1]
            events.append(e); offers.append(offer)
        socket = AsyncMock()
        socket.recv.side_effect = [json.dumps(events + [['synced']])] + [
            json.dumps(offers[i:i + 50] + [['ok']]) for i in range(0, 123, 50)]
        quotes, skipped = await collect(socket)
        self.assertEqual((len(quotes), skipped), (369, 0))
        batches = [json.loads(call.args[0])[1] for call in socket.send.call_args_list]
        self.assertEqual([len(batch) for batch in batches], [50, 50, 23])
        self.assertEqual(len({q.league for q in quotes}), 10)
        socket = AsyncMock()
        socket.recv.side_effect = [json.dumps(events + [['synced']]),
                                   json.dumps(offers[:50] + [['ok']]), json.dumps([['error']])]
        with self.assertRaises(ValueError):
            await collect(socket)

    async def test_missing_or_demo_session_fails_without_connection(self):
        for token in ['', 'demo-example', 'REDACTED']:
            with patch.dict(os.environ, {'BETINASIA_SESSION_TOKEN': token}):
                self.assertEqual(session_token(), '')
                with self.assertRaises(RuntimeError):
                    await fetch_quotes()

    async def test_chromium_token_replaces_old_safari_token_without_restart(self):
        with tempfile.TemporaryDirectory() as folder, patch(
                'backend.app.providers.betinasia.TOKEN_FILE', Path(folder) / 'session_token'), patch.dict(
                os.environ, {'BETINASIA_SESSION_TOKEN': 'old-safari-token'}):
            self.assertEqual(session_token(), 'old-safari-token')
            self.assertEqual(token_from_websocket(
                'wss://black.betinasia.com/cpricefeed/?token=chromium-token&lang=en'), 'chromium-token')
            for url in ('wss://other.example/cpricefeed/?token=stolen',
                        'https://black.betinasia.com/cpricefeed/?token=stolen',
                        'wss://black.betinasia.com/cpricefeed/?token=one&token=two',
                        'wss://black.betinasia.com/cpricefeed/?token=demo-public'):
                self.assertEqual(token_from_websocket(url), '')
            save_session_token('chromium-token')
            self.assertEqual(session_token(), 'chromium-token')
            self.assertEqual((Path(folder) / 'session_token').stat().st_mode & 0o777, 0o600)

    async def test_hot_reload_after_rotation_and_removal(self):
        with patch.dict(os.environ, clear=True):
            save_session_token('old-file')
            token_file = self.env_file.parent / 'session_token'
            token_file.unlink()
            self.env_file.write_text('BETINASIA_SESSION_TOKEN=updated')
            self.assertEqual(session_token(), 'updated')
            self.env_file.write_text('BETINASIA_SESSION_TOKEN=rotated')
            self.assertEqual(session_token(), 'rotated')
            save_session_token('new-login')
            self.env_file.touch()
            self.assertEqual(session_token(), 'new-login')
            token_file.unlink()
            self.env_file.unlink()
            self.assertEqual(session_token(), '')

    async def test_rotation_during_request_retries_once(self):
        with patch('backend.app.providers.betinasia.session_token', side_effect=['first', 'second']), patch(
                'backend.app.providers.betinasia._snapshot', side_effect=[OSError(), ([], 0)]) as fetch:
            self.assertEqual(await fetch_quotes(), ([], 0))
            self.assertEqual([call.args[0] for call in fetch.await_args_list], ['first', 'second'])

    async def test_unchanged_token_not_retried(self):
        with patch('backend.app.providers.betinasia.session_token', return_value='same'), patch(
                'backend.app.providers.betinasia._snapshot', side_effect=OSError()) as fetch:
            with self.assertRaises(RuntimeError):
                await fetch_quotes()
            fetch.assert_awaited_once()

    async def test_connection_uses_verified_ca_bundle(self):
        socket = AsyncMock()
        connection = AsyncMock()
        connection.__aenter__.return_value = socket
        with patch.dict(os.environ, {'BETINASIA_SESSION_TOKEN': 'test-private-value'}), patch(
                'websockets.asyncio.client.connect', return_value=connection) as connect, patch(
                'backend.app.providers.betinasia.collect', new=AsyncMock(return_value=([], 0))):
            await fetch_quotes()
        context = connect.call_args.kwargs['ssl']
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertGreater(len(context.get_ca_certs()), 0)

    async def test_connection_error_does_not_expose_token(self):
        with patch.dict(os.environ, {'BETINASIA_SESSION_TOKEN': 'test-private-value'}), patch(
                'websockets.asyncio.client.connect', side_effect=RuntimeError('wss://example/?token=test-private-value')):
            with self.assertRaises(RuntimeError) as error:
                await fetch_quotes()
            self.assertNotIn('test-private-value', str(error.exception))
            self.assertIsNone(error.exception.__cause__)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name); db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.client = TestClient(app)
        self.clock = patch('backend.app.betinasia.utcnow', return_value=NOW); self.clock.start()

    def tearDown(self):
        self.clock.stop()
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def test_refresh_matching_error_preservation_and_rate_limit(self):
        s = state(); quotes, _ = s.quotes(s.watch_list(NOW), NOW)
        quotes = [quotes[0].model_copy(update={'decimal_odds': 2.4})]
        with patch('backend.app.betinasia.fetch_quotes', new=AsyncMock(return_value=(quotes, 0))):
            self.assertEqual(self.client.post('/api/betinasia/refresh').status_code, 200)
            self.assertEqual(self.client.post('/api/betinasia/refresh').status_code, 429)
        q = quotes[0]
        _insert_rows([('ref', q.league, q.kickoff.isoformat(), q.home_team, q.away_team, name,
                      2., 3.4, 4., 2.5, 1.9, 1.9, NOW.isoformat()) for name in ['Ref A', 'Ref B', 'Ref C']], source='live')
        with db.database() as c:
            c.execute('UPDATE odds SET captured_at=?', (NOW.isoformat(),))
            c.execute('UPDATE betinasia_sync SET last_attempt=NULL')
        picks = get_recommendations(NOW).recommendations
        self.assertEqual(len(picks), 1)
        self.assertEqual((picks[0].bookmaker_id, picks[0].quote_source), ('betinasia', 'betinasia:cpricefeed'))
        with patch('backend.app.betinasia.fetch_quotes', new=AsyncMock(side_effect=RuntimeError('Expired session'))):
            self.assertEqual(self.client.post('/api/betinasia/refresh').status_code, 502)
        stored = self.client.get('/api/betinasia/odds').json()
        self.assertEqual(len(stored['quotes']), 1)
        self.assertEqual(stored['status']['error'], 'Expired session')
        self.assertEqual(get_recommendations(NOW + timedelta(minutes=6)).recommendations, [])
