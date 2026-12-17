"""Captured sports-response parsing, isolated persistence and mocked transport tests."""
import tempfile
import copy
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app import database as db
from backend.app.coolbet import CoolbetMatch, store_snapshot
from backend.tests.legacy_main import app
from backend.app.providers.coolbet import normalize_api
from backend.app.providers.reddice import ReddiceQuote
from backend.app.recommendations import get_recommendations


class CoolbetTests(unittest.TestCase):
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

    def match(self, **changes):
        return CoolbetMatch(**(dict(event_id='match', market_id='result', league='Test',
            home_team='Home', away_team='Away', kickoff=self.now + timedelta(hours=2),
            sport='football', period='full_time', status='open', live=False,
            home_odds=2.4, draw_odds=3.4, away_odds=4.) | changes))

    def test_direct_coolbet_prices_generate_edge_without_odds_api(self):
        store_snapshot([self.match()], self.now, now=self.now)
        with db.database() as connection:
            for book in ('reddice', 'marathonbet', 'norsk_tipping'):
                for outcome, price in [('Home', 2.), ('Uavgjort', 3.4), ('Away', 4.)]:
                    q = ReddiceQuote(id=outcome, event_id='reference', league='Test', home_team='Home',
                        away_team='Away', kickoff=self.now + timedelta(hours=2), market='1X2',
                        selection=outcome, decimal_odds=price, observed_at=self.now)
                    connection.execute(f'INSERT INTO {book}_quotes VALUES (?, ?)', (q.id, q.model_dump_json()))
        with patch('backend.app.service.fetch_football_odds', AsyncMock(side_effect=AssertionError)) as paid:
            pick = next(p for p in get_recommendations(self.now).recommendations if p.bookmaker_id == 'coolbet')
            self.assertAlmostEqual(pick.edge, (1/2)/(1/2+1/3.4+1/4)*2.4-1)
            self.assertEqual(pick.quote_source, 'coolbet:direct-snapshot')
            self.assertEqual(pick.expires_at, (self.now + timedelta(minutes=5)).isoformat())
            self.assertEqual(get_recommendations(self.now + timedelta(minutes=5)).recommendations, [])
            paid.assert_not_awaited()

    def test_atomic_replacement_and_no_timestamp_renewal(self):
        store_snapshot([self.match()], self.now, now=self.now)
        for matches, timestamp in [([self.match(), self.match()], self.now),
                                   ([self.match()], self.now - timedelta(seconds=1)),
                                   ([self.match()], self.now - timedelta(minutes=5)),
                                   ([self.match()], self.now + timedelta(seconds=1)),
                                   ([self.match(kickoff=self.now)], self.now)]:
            with self.assertRaises(ValueError):
                store_snapshot(matches, timestamp, now=self.now)
            with db.database() as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM coolbet_quotes').fetchone()[0], 3)
        store_snapshot([], self.now + timedelta(seconds=1), now=self.now + timedelta(seconds=1))
        with db.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM coolbet_quotes').fetchone()[0], 0)

    def test_rejects_unsupported_markets_and_bad_prices(self):
        for changes in ({'live': True}, {'sport': 'tennis'}, {'status': 'suspended'},
                        {'period': 'first_half'}, {'home_odds': float('nan')}, {'home_odds': 1},
                        {'home_team': 'Away'}, {'home_team': ' '}, {'kickoff': '2026-09-28T12:00:00'}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.match(**changes)

    def test_refresh_failure_preserves_prices_and_applies_cooldown(self):
        store_snapshot([self.match()], self.now, now=self.now)
        with TestClient(app) as client, patch('backend.app.coolbet.fetch_matches',
                AsyncMock(side_effect=RuntimeError('Coolbet svarte HTTP 403. Tilgang blokkert av Coolbet.'))) as fetch:
            result = client.post('/api/coolbet/refresh')
            self.assertEqual(result.status_code, 502)
            saved = client.get('/api/coolbet/odds').json()
            self.assertEqual(len(saved['quotes']), 3)
            self.assertEqual(datetime.fromisoformat(saved['quotes'][0]['observed_at'].replace('Z', '+00:00')), self.now)
            self.assertIn('HTTP 403', saved['status']['error'])
            self.assertEqual(client.post('/api/coolbet/refresh').status_code, 429)
            fetch.assert_awaited_once()

    def test_successful_refresh_persists_and_clears_old_errors(self):
        with TestClient(app) as client, patch('backend.app.coolbet.fetch_matches',
                AsyncMock(return_value=([self.match()], self.now, 4))):
            response = client.post('/api/coolbet/refresh')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json()['quotes']), 3)
            self.assertEqual(response.json()['status']['skipped'], 4)
            self.assertIsNone(response.json()['status']['error'])

    def test_status_exposes_configured_transport_without_claiming_success(self):
        with TestClient(app) as client:
            response = client.get('/api/coolbet/odds')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()['automatic_fetch_available'])
            self.assertIsNone(response.json()['status'])
            self.assertEqual(response.json()['quotes'], [])
            book = next(b for b in client.get('/api/recommendations').json()['bookmakers'] if b['id'] == 'coolbet')
            self.assertTrue(book['feed_available'])
            self.assertIn('Awaiting', book['status'])


class CoolbetParserTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path('backend/tests/fixtures/coolbet_football.json').read_text())
        self.now = datetime.fromisoformat(self.data['captured_at'])

    def normalize(self):
        return normalize_api(self.data['categories'], self.data['prices'], self.now)

    def test_captured_football_response_joins_three_prices(self):
        matches, skipped = self.normalize()
        self.assertEqual(len(matches), 2)
        self.assertEqual(skipped, 0)
        first = matches[0]
        self.assertEqual(first.home_team, 'RC Lens')
        self.assertEqual(first.away_team, 'Sporting CP')
        self.assertEqual(first.market_id, '671957423')
        event = self.data['categories']['categories'][0]['matches'][0]
        for outcome, field in zip(event['markets'][0]['outcomes'], ['home_odds', 'draw_odds', 'away_odds']):
            self.assertEqual(getattr(first, field), self.data['prices'][str(outcome['id'])]['value'])

    def test_price_missing_or_wrong_identity_rejects_snapshot(self):
        original = copy.deepcopy(self.data)
        key = next(iter(self.data['prices']))
        for field in ('missing', 'match_id', 'market_id', 'outcome_id', 'value'):
            with self.subTest(field=field):
                self.data = copy.deepcopy(original)
                if field == 'missing':
                    del self.data['prices'][key]
                else:
                    self.data['prices'][key][field] = 0
                with self.assertRaises(ValueError):
                    self.normalize()

    def test_live_suspended_and_nonfootball_never_enter_results(self):
        original = copy.deepcopy(self.data)
        for mutation in ('live', 'sport', 'market', 'outcome', 'price', 'started'):
            with self.subTest(mutation=mutation):
                self.data = copy.deepcopy(original)
                cat = self.data['categories']['categories'][0]
                event = cat['matches'][0]
                market = event['markets'][0]
                if mutation == 'live': event['inplay'] = True
                if mutation == 'sport': cat['sport_id'] = 9
                if mutation == 'market': market['status'] = 'SUSPENDED'
                if mutation == 'outcome': market['outcomes'][0]['status'] = 'SUSPENDED'
                if mutation == 'price': self.data['prices'][str(market['outcomes'][0]['id'])]['status'] = 'SUSPENDED'
                if mutation == 'started': event['match_start'] = self.now.isoformat()
                matches, skipped = self.normalize()
                self.assertEqual(len(matches), 1)
                self.assertEqual(skipped, 1)

    def test_unknown_format_duplicate_or_wrong_period_rejected(self):
        original = copy.deepcopy(self.data)
        for mutation in ('duplicate', 'period', 'format'):
            self.data = copy.deepcopy(original)
            event = self.data['categories']['categories'][0]['matches'][0]
            if mutation == 'duplicate': self.data['categories']['categories'][0]['matches'].append(event)
            if mutation == 'period': event['markets'][0]['sequence'] = 1
            if mutation == 'format': del self.data['categories']['filterUsed']
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.normalize()


