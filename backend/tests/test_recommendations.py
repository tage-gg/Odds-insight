import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app import database as db
from backend.tests.legacy_main import app
from backend.app.bookmakers import safe_link
from backend.app.recommendations import get_recommendations, suggested_stake
from backend.app.service import _insert_rows
from backend.app.target_quotes import TargetQuote, store_quotes


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_dir, self.original_path = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)

    def tearDown(self):
        db.DATA_DIR, db.DATABASE_PATH = self.original_dir, self.original_path
        self.temp.cleanup()

    def seed(self, fixture='match', source='live', names=('Ref A', 'Ref B', 'Ref C'),
             age=0, quote_age=0, line=2.5):
        rows = [(fixture, 'Test League', (self.now + timedelta(hours=2)).isoformat(),
                 'Home', 'Away', name, 2.0, 3.4, 4.0, line, 1.9, 1.9,
                 (self.now - timedelta(minutes=quote_age)).isoformat()) for name in names]
        _insert_rows(rows, source=source)
        with db.database() as connection:
            connection.execute('UPDATE odds SET captured_at = ? WHERE fixture_id = ?',
                               ((self.now - timedelta(minutes=age)).isoformat(), fixture))

    def quote(self, **changes):
        values = dict(bookmaker_id='coolbet', fixture_id='match', home_team='Home', away_team='Away',
                      kickoff=self.now + timedelta(hours=2), market='h2h', outcome='home', decimal_odds=2.4,
                      observed_at=self.now, source_reference='test:authorised-feed')
        values.update(changes)
        return TargetQuote(**values)

    def save(self, **changes):
        quote = self.quote(**changes)
        store_quotes([quote], now=self.now)
        return quote

    def test_requires_real_funded_target_price(self):
        self.seed()
        self.assertEqual(get_recommendations(self.now).recommendations, [])
        self.save()
        pick = get_recommendations(self.now).recommendations[0]
        self.assertEqual(pick.bookmaker, 'Coolbet')
        self.assertEqual(pick.selection, 'Home to win')
        expected_probability = (1 / 2.0) / (1 / 2.0 + 1 / 3.4 + 1 / 4.0)
        self.assertAlmostEqual(pick.edge, expected_probability * 2.4 - 1)
        self.assertEqual(pick.reference_bankroll_eur, 10)
        self.assertEqual(pick.suggested_stake_eur, 1.06)
        self.assertEqual(pick.link_type, 'homepage')
        self.assertEqual(pick.bookmaker_url, 'https://coolbet.com/')
        for key in ('decimal_odds', 'consensus_probability', 'fair_odds'):
            self.assertNotIn(key, pick.model_dump())

    def test_preexisting_odds_api_targets_never_appear(self):
        self.seed()
        quote = self.quote()
        store_quotes([quote], now=self.now, source='the-odds-api')
        feed = get_recommendations(self.now)
        self.assertEqual(feed.recommendations, [])
        self.assertEqual(feed.saved_fixtures, 0)
        self.assertIsNone(feed.last_fetched_at)

    def test_stakes_use_full_kelly_round_down_and_respect_minimum(self):
        self.assertEqual(suggested_stake(.04, 3), .20)
        self.assertEqual(suggested_stake(.10, 2.5), .66)
        self.assertEqual(suggested_stake(.20, 2), 2.00)
        self.assertEqual(suggested_stake(.03, 100), 0)
        self.assertEqual(suggested_stake(.03, 4), .10)
        self.assertEqual(suggested_stake(.03, 4.1), 0)
        self.assertEqual(suggested_stake(-.01, 2), 0)
        self.assertEqual(suggested_stake(2, 2), 10)

    def test_all_seven_targets_supported_and_no_other_destinations(self):
        self.seed()
        for key in ('reddice', 'marathonbet', 'betinasia', 'coolbet', 'norsk_tipping', 'betway', 'polymarket'):
            with db.database() as connection:
                connection.execute('DELETE FROM target_quotes')
            self.save(bookmaker_id=key)
            self.assertEqual(get_recommendations(self.now).recommendations[0].bookmaker_id, key)
        with self.assertRaises(ValidationError):
            self.quote(bookmaker_id='betsson')
        self.assertEqual(len([b for b in get_recommendations(self.now).bookmakers if not b.get('reference_only')]), 7)

    def test_reference_excludes_funded_and_duplicate_regional_books(self):
        self.seed(names=('Coolbet', 'Marathon Bet', 'Ref A'))
        self.save()
        self.assertEqual(get_recommendations(self.now).recommendations, [])
        with db.database() as connection:
            connection.execute('DELETE FROM odds')
        self.seed(names=('Unibet (UK)', 'Unibet (FR)', 'Ref A'))
        self.assertEqual(get_recommendations(self.now).recommendations, [])

    def test_target_price_drives_edge_not_reference_best_price(self):
        self.seed()
        self.save(decimal_odds=1.5)
        self.assertEqual(get_recommendations(self.now).recommendations, [])
        self.save(decimal_odds=2.4)
        self.assertEqual(len(get_recommendations(self.now).recommendations), 1)
        self.save(decimal_odds=8)
        self.assertEqual(get_recommendations(self.now).recommendations, [])

    def test_target_expires_at_five_minutes(self):
        self.seed()
        self.save()
        pick = get_recommendations(self.now).recommendations[0]
        self.assertEqual(pick.expires_at, (self.now + timedelta(minutes=5)).isoformat())
        self.assertEqual(get_recommendations(self.now + timedelta(minutes=5)).recommendations, [])

    def test_stale_and_demo_references_never_qualify(self):
        for source, age, quote_age in [('demo', 0, 0), ('csv', 0, 0), ('unknown', 0, 0), ('live', 30, 0), ('live', 0, 30)]:
            self.seed(source=source, age=age, quote_age=quote_age)
            self.save()
            self.assertEqual(get_recommendations(self.now).recommendations, [])

    def test_wrong_fixture_or_started_match_rejected(self):
        self.seed()
        for changes in ({'home_team': 'Wrong'}, {'fixture_id': 'missing'}, {'kickoff': self.now},
                        {'observed_at': self.now + timedelta(seconds=1)}, {'observed_at': self.now - timedelta(minutes=5)}):
            with self.assertRaises(ValueError):
                self.save(**changes)

    def test_totals_require_matching_line_and_three_references(self):
        self.seed()
        self.save(market='totals', outcome='over', line=2.5, decimal_odds=2.1)
        self.assertEqual(get_recommendations(self.now).recommendations[0].selection, 'Over 2.5 goals')
        with db.database() as connection:
            connection.execute("UPDATE odds SET total_line = 3.5 WHERE bookmaker = 'Ref C'")
        self.assertEqual(get_recommendations(self.now).recommendations, [])
        with self.assertRaises(ValidationError):
            self.quote(market='totals', outcome='over', line=2.25)

    def test_link_validation_and_provider_link(self):
        self.seed()
        for url in ('javascript:alert(1)', 'https://coolbet.com.evil.test/', 'https://coolbet.com@evil.test/',
                    'http://coolbet.com/', 'https://coolbet.com:8080/', 'https://user:password@coolbet.com/',
                    'https://coolbet.com\\@evil.test/', 'https://evil.test/?next=coolbet.com'):
            self.assertIsNone(safe_link('coolbet', url))
            with self.assertRaises(ValidationError):
                self.quote(event_url=url)
        self.save(event_url='https://www.coolbet.com/match/123')
        self.assertEqual(get_recommendations(self.now).recommendations[0].link_type, 'provider_link')

    def test_changed_price_invalidates_prepared_ticket(self):
        self.seed()
        self.save()
        with TestClient(app) as client:
            pick = client.get('/api/recommendations').json()['recommendations'][0]
            path = '/api/recommendations/' + pick['id'] + '/prepare'
            result = client.post(path).json()
            self.assertFalse(result['bet_placed'])
            self.assertEqual(result['placement_mode'], 'bookmaker_confirmation')
            self.save(decimal_odds=2.35)
            self.assertEqual(client.post(path).status_code, 409)
            self.assertEqual(client.post('/api/place-bet').status_code, 404)

    def test_import_auth_atomicity_and_no_credentials_in_feed(self):
        self.seed()
        with TestClient(app) as client, patch.dict(os.environ, {'TARGET_QUOTES_IMPORT_TOKEN': 'private-test-token'}):
            payload = {'quotes': [self.quote().model_dump(mode='json')]}
            self.assertEqual(client.post('/api/import/target-quotes', json=payload).status_code, 401)
            response = client.post('/api/import/target-quotes', json=payload, headers={'X-Import-Token': 'private-test-token'})
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('private-test-token', client.get('/api/recommendations').text)
            with db.database() as connection:
                connection.execute('DELETE FROM target_quotes')
            payload['quotes'].append(self.quote(fixture_id='missing').model_dump(mode='json'))
            self.assertEqual(client.post('/api/import/target-quotes', json=payload, headers={'X-Import-Token': 'private-test-token'}).status_code, 400)
            self.assertEqual(client.get('/api/recommendations').json()['recommendations'], [])

    def test_old_quote_cannot_replace_new_quote(self):
        self.seed()
        self.save()
        self.save(decimal_odds=1.1, observed_at=self.now - timedelta(seconds=30))
        self.assertEqual(len(get_recommendations(self.now).recommendations), 1)

    def test_returns_all_qualifying_selections_per_fixture_without_limit(self):
        for i in range(12):
            self.seed(fixture=str(i))
            self.save(fixture_id=str(i))
            self.save(fixture_id=str(i), bookmaker_id='reddice')
            self.save(fixture_id=str(i), market='totals', outcome='over', line=2.5, decimal_odds=2.1)
        for include_expired in (False, True):
            with self.subTest(include_expired=include_expired):
                feed = get_recommendations(self.now, include_expired=include_expired)
                self.assertEqual(feed.fixtures_checked, 12)
                self.assertEqual(len(feed.recommendations), 36)
                self.assertEqual(len({pick.id for pick in feed.recommendations}), 36)
                self.assertEqual({pick.fixture_id for pick in feed.recommendations},
                                 {str(i) for i in range(12)})
                edges = [pick.edge for pick in feed.recommendations]
                self.assertEqual(edges, sorted(edges, reverse=True))

    def test_positive_edges_are_shown_even_with_small_stakes(self):
        self.seed()
        for odds, expected_stake in ((4.31, 0), (4.32, .10), (4.34, .11)):
            self.save(outcome='away', decimal_odds=odds)
            for include_expired in (False, True):
                with self.subTest(odds=odds, include_expired=include_expired):
                    picks = get_recommendations(self.now, include_expired=include_expired).recommendations
                    if expected_stake is None:
                        self.assertEqual(picks, [])
                    else:
                        self.assertEqual(len(picks), 1)
                        self.assertEqual(picks[0].suggested_stake_eur, expected_stake)

    def test_expired_saved_scan_survives_restart_without_provider_requests(self):
        self.seed()
        self.save()
        with db.database() as connection:
            connection.execute("UPDATE odds SET captured_at = ?, quote_updated_at = ?",
                               ((self.now - timedelta(hours=1)).isoformat(),) * 2)
            connection.execute("UPDATE target_quotes SET payload = json_set(payload, '$.observed_at', ?)",
                               ((self.now - timedelta(hours=1)).isoformat(),))
        with patch('backend.app.service.fetch_football_odds', AsyncMock(side_effect=AssertionError('Unexpected provider request'))) as provider:
            for _ in range(2):
                with TestClient(app) as client:
                    self.assertEqual(client.get('/api/recommendations').json()['recommendations'], [])
                    feed = client.get('/api/recommendations?include_expired=true').json()
                    self.assertTrue(feed['includes_expired'])
                    self.assertEqual(feed['saved_fixtures'], 1)
                    self.assertEqual(len(feed['recommendations']), 1)
                    pick = feed['recommendations'][0]
                    self.assertLess(datetime.fromisoformat(pick['expires_at']), self.now)
                    self.assertEqual(client.post('/api/recommendations/' + pick['id'] + '/prepare').status_code, 409)
            provider.assert_not_awaited()

    def test_saved_preview_still_excludes_started_fixtures(self):
        self.seed()
        self.save()
        self.assertEqual(get_recommendations(self.now + timedelta(hours=3), include_expired=True).recommendations, [])

    def test_startup_local_scans_and_review_never_call_provider(self):
        self.seed()
        self.save()
        with patch('backend.app.service.fetch_football_odds', AsyncMock(side_effect=AssertionError('Unexpected provider request'))) as provider:
            with TestClient(app) as client:
                for _ in range(3):
                    response = client.get('/api/recommendations')
                    self.assertEqual(response.status_code, 200)
                pick = response.json()['recommendations'][0]
                self.assertEqual(client.post('/api/recommendations/' + pick['id'] + '/prepare').status_code, 200)
                with db.database() as connection:
                    connection.execute("UPDATE odds SET quote_updated_at = '2000-01-01T00:00:00Z'")
                self.assertEqual(client.get('/api/recommendations').json()['recommendations'], [])
            provider.assert_not_awaited()

    def test_provider_refresh_is_reference_only(self):
        event = {'id': 'match', 'commence_time': (self.now + timedelta(hours=2)).isoformat(),
                 'home_team': 'Home', 'away_team': 'Away', 'sport_title': 'Test League',
                 'bookmakers': [{'key': key, 'title': name, 'last_update': self.now.isoformat(), 'markets': [
                     {'key': 'h2h', 'outcomes': [{'name': 'Home', 'price': price}, {'name': 'Draw', 'price': 3.4},
                                                {'name': 'Away', 'price': 4.0}]}]}
                     for key, name, price in [('ref_a', 'Ref A', 2), ('ref_b', 'Ref B', 2), ('ref_c', 'Ref C', 2), ('coolbet', 'Coolbet', 2.4)]]}
        with TestClient(app) as client:
            with patch('backend.app.service.fetch_football_odds', AsyncMock(return_value=[event])):
                self.assertEqual(client.post('/api/refresh-real-odds').status_code, 200)
            self.assertEqual(client.get('/api/recommendations').json()['recommendations'], [])
            event['bookmakers'].pop()
            with patch('backend.app.service.fetch_football_odds', AsyncMock(return_value=[event])):
                self.assertEqual(client.post('/api/refresh-real-odds').status_code, 200)
            self.assertEqual(client.get('/api/recommendations').json()['recommendations'], [])

    def test_csv_import_and_migration(self):
        self.seed()
        db.initialize_database()
        with TestClient(app) as client:
            payload = Path('sample-data/premier_league_odds.csv').read_bytes()
            self.assertEqual(client.post('/api/import/csv', files={'file': ('sample.csv', payload, 'text/csv')}).status_code, 200)
            self.assertTrue(client.get('/api/fixtures').json())
            self.assertEqual(client.get('/api/recommendations').json()['recommendations'], [])


if __name__ == '__main__':
    unittest.main()
