import copy
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from backend.app import database as db
from backend.tests.legacy_main import app
from backend.app.providers.reddice import normalize_cards, URL

NOW = datetime(2026, 9, 22, 18, 0, tzinfo=timezone.utc)


def card():
    return dict(sport='soccer', league='Test league', date='24/09 • 20:45', teams=['Home', 'Away'], markets=[
        [dict(label=label, price=price, disabled=False) for label, price in [('1', '1.76'), ('Uavgjort', '4.00'), ('2', '4.33')]],
    ])


class ParserTests(unittest.TestCase):
    def test_normalization_timezone_and_stable_identity(self):
        quotes, skipped = normalize_cards([card()], NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual(quotes[0].kickoff.astimezone(timezone.utc).hour, 18)
        changed = card()
        changed['markets'][0][0]['price'] = '1.88'
        updated, _ = normalize_cards([changed], NOW + timedelta(seconds=1))
        self.assertEqual(quotes[0].id, updated[0].id)
        self.assertEqual(updated[0].decimal_odds, 1.88)

    def test_live_other_sports_invalid_odds_and_suspensions(self):
        for field, value in [('sport', 'tennis'), ('date', 'LIVE 42:00'), ('date', '22/09 • 19:00'), ('teams', ['Home'])]:
            row = card(); row[field] = value
            self.assertEqual(normalize_cards([row], NOW)[0], [])
        row = card()
        row['markets'][0][0]['disabled'] = True
        row['markets'][0][1]['price'] = 'NaN'
        row['markets'][0][2]['price'] = '0.50'
        self.assertEqual(normalize_cards([row], NOW)[0], [])

    def test_market_identity_and_totals_lines(self):
        row = card()
        row['markets'] = [[dict(label='Over 2.5', price='1,90', disabled=False), dict(label='Under 3.5', price='1.80', disabled=False)]]
        self.assertEqual(normalize_cards([row], NOW)[0], [])
        row['markets'][0][1]['label'] = 'Under 2.5'
        self.assertEqual(len(normalize_cards([row], NOW)[0]), 2)
        row['markets'] = [[dict(label='1', price='1.9', disabled=False), dict(label='2', price='1.8', disabled=False)]]
        self.assertEqual(normalize_cards([row], NOW)[0], [])

    def test_year_rollover_and_dst_ambiguity(self):
        row = card(); row['date'] = '02/01 • 20:00'
        quotes, _ = normalize_cards([row], datetime(2026, 12, 31, tzinfo=timezone.utc))
        self.assertEqual(quotes[0].kickoff.year, 2027)
        row['date'] = '25/10 • 02:30'
        self.assertEqual(normalize_cards([row], NOW)[0], [])


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name); db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.client = TestClient(app)
        self.clock = patch('backend.app.reddice.utcnow', return_value=NOW)
        self.clock.start()

    def tearDown(self):
        self.clock.stop()
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def snapshot(self):
        return dict(source_url=URL, observed_at=NOW.isoformat(), cards=[card()])

    def seed(self):
        response = self.client.post('/api/reddice/import-snapshot', json=self.snapshot())
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['quotes'][0]

    def test_manual_crud_persists_original_quote_and_does_not_generate_picks(self):
        quote = self.seed()
        self.assertEqual(self.client.get('/api/reddice/recommendations').json(), [])
        response = self.client.post('/api/reddice/recommendations', json=dict(quote_id=quote['id'], quote_observed_at=quote['observed_at'], note='My own assessment'))
        self.assertEqual(response.status_code, 201, response.text)
        note = response.json()
        with db.database() as connection:
            connection.execute('DELETE FROM reddice_quotes')
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM target_quotes').fetchone()[0], 0)
        saved = self.client.get('/api/reddice/recommendations').json()[0]
        self.assertEqual(saved['quote']['decimal_odds'], quote['decimal_odds'])
        self.assertEqual(self.client.put('/api/reddice/recommendations/' + note['id'], json={'note':'Edited'}).status_code, 200)
        self.assertEqual(self.client.delete('/api/reddice/recommendations/' + note['id']).status_code, 204)
        self.assertEqual(self.client.get('/api/reddice/recommendations').json(), [])

    def test_rejects_stale_changed_empty_and_unknown_selection(self):
        quote = self.seed()
        request = dict(quote_id=quote['id'], quote_observed_at=quote['observed_at'], note='Assessment')
        self.assertEqual(self.client.post('/api/reddice/recommendations', json={**request, 'note':'  '}).status_code, 422)
        self.assertEqual(self.client.post('/api/reddice/recommendations', json={**request, 'quote_id':'unknown'}).status_code, 404)
        self.assertEqual(self.client.post('/api/reddice/recommendations', json={**request, 'quote_observed_at':(NOW-timedelta(seconds=1)).isoformat()}).status_code, 409)
        with patch('backend.app.reddice.utcnow', return_value=NOW+timedelta(minutes=6)):
            self.assertTrue(self.client.get('/api/reddice/odds').json()['quotes'][0]['stale'])
            self.assertEqual(self.client.post('/api/reddice/recommendations', json=request).status_code, 409)

    def test_failed_refresh_preserves_snapshot_and_rate_limits_retry(self):
        quote = self.seed()
        with patch('backend.app.reddice.fetch_quotes', new=AsyncMock(side_effect=RuntimeError('Blocked'))):
            self.assertEqual(self.client.post('/api/reddice/refresh').status_code, 502)
            self.assertEqual(self.client.post('/api/reddice/refresh').status_code, 429)
        feed = self.client.get('/api/reddice/odds').json()
        self.assertEqual(feed['quotes'][0]['id'], quote['id'])
        self.assertEqual(feed['status']['error'], 'Blocked')

    def test_success_replaces_removed_prices(self):
        self.seed()
        quotes, _ = normalize_cards([card()], NOW)
        with patch('backend.app.reddice.fetch_quotes', new=AsyncMock(return_value=(quotes[:1], 0))):
            response = self.client.post('/api/reddice/refresh')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['quotes']), 1)

    def test_import_rejects_old_future_bad_and_empty_snapshots(self):
        self.seed()
        for changes in [{'observed_at':(NOW-timedelta(minutes=6)).isoformat()}, {'observed_at':(NOW+timedelta(minutes=1)).isoformat()}, {'source_url':'https://example.com'}, {'cards':[{}]}]:
            response = self.client.post('/api/reddice/import-snapshot', json={**self.snapshot(), **changes})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(len(self.client.get('/api/reddice/odds').json()['quotes']), 3)
