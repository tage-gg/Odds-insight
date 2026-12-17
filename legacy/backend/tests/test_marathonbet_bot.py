import tempfile
import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from starlette.requests import Request

from backend.app import database as db
from backend.app import marathonbet_bot as bot
from backend.app.providers.marathonbet import MarathonQuote
from backend.app.direct_markets import add_direct_fixtures
from backend.app import marathonbet_live as live
from backend.app.marathonbet_live import (CouponCheckError, Placement, coupon_minimum,
                                          coupon_link_matches, fixture_names_from_title,
                                          parse_minimum, parse_price)
from backend.app.account_sync import BalanceCheckError


class MarathonbetBotTests(unittest.TestCase):
    def setUp(self):
        self.env_patcher = patch.dict(os.environ, {'MARATHONBET_BOT_LIVE_ENABLED': 'false',
                                                   'MARATHONBET_BOT_ONE_CLICK_DISABLED_CONFIRMED': 'false'})
        self.env_patcher.start()
        self.temp = tempfile.TemporaryDirectory()
        self.original_dir, self.original_path = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.now = datetime(2026, 10, 3, 12, tzinfo=timezone.utc)
        with db.database() as connection:
            connection.execute('INSERT INTO fixtures(fixture_id, kickoff, home_team, away_team) VALUES (?, ?, ?, ?)',
                               ('fixture', (self.now + timedelta(hours=2)).isoformat(), 'Home', 'Away'))

    def tearDown(self):
        db.DATA_DIR, db.DATABASE_PATH = self.original_dir, self.original_path
        self.temp.cleanup()
        self.env_patcher.stop()

    def test_full_kelly_rounds_down_and_caps(self):
        self.assertEqual(bot.full_kelly_stake('100', '.10', '2', '100'), Decimal('10.00'))
        self.assertEqual(bot.full_kelly_stake('1000', '.20', '2', '10'), Decimal('10.00'))
        self.assertEqual(bot.full_kelly_stake('10', '.03', '4.1', '10'), Decimal('0.09'))
        self.assertEqual(bot.full_kelly_stake('100', '-.01', '2', '10'), Decimal('0.00'))

    def test_coupon_minimum_and_price_must_match(self):
        self.assertEqual(parse_minimum('Amount, min 2.16 NOK', 'NOK'), Decimal('2.16'))
        self.assertEqual(parse_price('2\n8.20', '2'), Decimal('8.20'))
        with self.assertRaises(ValueError):
            parse_minimum('Amount, min 2.16 EUR', 'NOK')
        with self.assertRaises(ValueError):
            parse_price('X 8.20', '2')
        amount = SimpleNamespace(get_attribute=lambda name: {
            'placeholder': 'Amount', 'aria-label': 'Amount, min 2.16 NOK'}[name])
        self.assertEqual(coupon_minimum(amount, 'NOK'), Decimal('2.16'))
        with self.assertRaises(CouponCheckError):
            coupon_minimum(amount, 'EUR')

    def test_diagnostic_hold_duration_is_bounded(self):
        with patch.dict(os.environ, {'MARATHONBET_BOT_DIAGNOSTIC_HOLD_SECONDS': '180'}):
            self.assertEqual(live.diagnostic_hold_seconds(), 180)
        with patch.dict(os.environ, {'MARATHONBET_BOT_DIAGNOSTIC_HOLD_SECONDS': '999'}):
            self.assertEqual(live.diagnostic_hold_seconds(), 300)
        with patch.dict(os.environ, {'MARATHONBET_BOT_DIAGNOSTIC_HOLD_SECONDS': '0'}):
            self.assertEqual(live.diagnostic_hold_seconds(), 0)

    def test_event_title_matches_known_aliases_in_correct_order(self):
        title = ('Koln vs Borussia Monchengladbach on 11.10.2026 (GMT) '
                 'in the Bundesliga (Football): betting odds at Mbet (Marathonbet)')
        self.assertEqual(fixture_names_from_title(title, '1. FC Köln', 'Borussia Mönchengladbach'),
                         ('Koln', 'Borussia Monchengladbach'))
        self.assertIsNone(fixture_names_from_title(title, 'Borussia Mönchengladbach', '1. FC Köln'))
        self.assertIsNone(fixture_names_from_title(title.replace('Koln', 'Dortmund'),
                                                    '1. FC Köln', 'Borussia Mönchengladbach'))
        self.assertIsNone(fixture_names_from_title('Loading...',
                                                    '1. FC Köln', 'Borussia Mönchengladbach'))

    def test_coupon_link_requires_exact_event_and_selected_result(self):
        url = ('https://new.marathonbet.com/en/betting/event/football/'
               'women-norway-toppserien-women/honefoss-women-vs-bodo-glimt-women')
        label = ('Match Result: Bodo/Glimt Women to Win\n'
                 'Honefoss Women vs Bodo/Glimt Women Tomorrow 13:00')
        self.assertTrue(coupon_link_matches(label, url, url, 'Bodø/Glimt Kvinner', '2'))
        self.assertFalse(coupon_link_matches(label, url, url, 'Honefoss Women', '1'))
        self.assertFalse(coupon_link_matches(label, url + '-other', url,
                                             'Bodo/Glimt Women', '2'))
        self.assertFalse(coupon_link_matches(label, None, url, 'Bodo/Glimt Women', '2'))
        self.assertTrue(coupon_link_matches('Match Result: Draw\nHonefoss Women vs Bodo/Glimt Women',
                                            url, url, 'Draw', 'X'))
        self.assertFalse(coupon_link_matches(label, url, url, 'Draw', 'X'))

    def test_live_mode_requires_one_click_setting_confirmation(self):
        with patch.dict(os.environ, {'MARATHONBET_BOT_LIVE_ENABLED': 'true',
                                     'MARATHONBET_BOT_ONE_CLICK_DISABLED_CONFIRMED': 'false'}):
            self.assertFalse(bot.live_enabled())

    @unittest.skipUnless(os.getenv('RUN_LEGACY_BROWSER_TESTS'), 'Requires retired Chromium setup')
    def test_coupon_uses_accessible_selection_label_with_fixture_only_link_text(self):
        from playwright.sync_api import sync_playwright
        url = 'https://new.marathonbet.com/en/betting/event/football/france-ligue-1/lille-vs-le-havre'
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_content(f'''<a href="{url}"
                    aria-label="Match Result: Le Havre to Win">Lille vs Le Havre</a>''')
                slip = page.get_by_role('link', name='Match Result: Le Havre to Win')
                self.assertFalse(coupon_link_matches(slip.inner_text(), url, url, 'Le Havre', '2'))
                self.assertTrue(coupon_link_matches(live.coupon_selection_label(slip),
                                                   slip.get_attribute('href'), url, 'Le Havre', '2'))
                self.assertFalse(coupon_link_matches(live.coupon_selection_label(slip),
                                                    url, url, 'Lille', '1'))
                page.set_content(f'''<span id="choice">Match Result: Le Havre to Win</span>
                    <a href="{url}" aria-labelledby="choice">Lille vs Le Havre</a>''')
                slip = page.get_by_role('link', name='Match Result: Le Havre to Win')
                self.assertTrue(coupon_link_matches(live.coupon_selection_label(slip),
                                                   slip.get_attribute('href'), url, 'Le Havre', '2'))
                page.set_content(f'''<a href="{url}"><span aria-label="Match Result: Le Havre to Win"></span>
                    <span aria-hidden="true">Lille vs Le Havre</span></a>''')
                slip = page.get_by_role('link', name='Match Result: Le Havre to Win')
                self.assertTrue(coupon_link_matches(live.coupon_selection_label(slip),
                                                   slip.get_attribute('href'), url, 'Le Havre', '2'))
                page.set_content(f'<a href="{url}">Match Result: Le Havre to Win</a>')
                slip = page.get_by_role('link', name='Match Result: Le Havre to Win')
                self.assertTrue(coupon_link_matches(live.coupon_selection_label(slip),
                                                   slip.get_attribute('href'), url, 'Le Havre', '2'))
            finally:
                browser.close()

    @unittest.skipUnless(os.getenv('RUN_LEGACY_BROWSER_TESTS'), 'Requires retired Chromium setup')
    def test_place_bet_button_accepts_amount_suffix_but_stays_unique(self):
        from playwright.sync_api import sync_playwright
        import re
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_content('<button>Place bet 12.00 NOK</button><button>Place Bet Settings</button>')
                buttons = page.get_by_role('button', name=re.compile(r'^Place Bet(?:\s|$)', re.I))
                self.assertEqual(buttons.count(), 2)
                page.set_content('<button>Place bet 12.00 NOK</button>')
                self.assertEqual(buttons.count(), 1)
            finally:
                browser.close()

    def test_order_reads_available_balance_in_same_browser_context(self):
        account_page = SimpleNamespace(goto=lambda *args, **kwargs: None,
                                       close=lambda: None)
        context = SimpleNamespace(new_page=lambda: account_page)
        config = {'currency': 'NOK'}
        with patch.object(live, 'read_balance', return_value='345.42') as reader:
            self.assertEqual(live.available_balance(context, config, 'NOK'), Decimal('345.42'))
        reader.assert_called_once_with(account_page, 'marathonbet', config)
        with self.assertRaises(BalanceCheckError):
            live.available_balance(context, config, 'EUR')
        with patch.object(live, 'read_balance', side_effect=ValueError('Sensitive page content')):
            with self.assertRaisesRegex(BalanceCheckError, 'Tilgjengelig saldo kunne ikke verifiseres') as error:
                live.available_balance(context, config, 'NOK')
        self.assertNotIn('Sensitive', str(error.exception))
        with patch.object(context, 'new_page', side_effect=RuntimeError('Sensitive browser error')):
            with self.assertRaisesRegex(BalanceCheckError, 'Tilgjengelig saldo kunne ikke verifiseres'):
                live.available_balance(context, config, 'NOK')

    def test_failure_stage_distinguishes_preflight_from_possible_submission(self):
        args = dict(event_url='https://new.marathonbet.com/en/betting/event/football/test',
                    home='Home', away='Away', selection='Home to win',
                    expected_odds=Decimal('2'), stake=Decimal('3'), currency='NOK')
        def fail_at(stage):
            def failure(**kwargs):
                kwargs['phase'][0] = stage
                raise RuntimeError('Sensitive browser error')
            return failure
        with patch.object(live, '_submit_single', side_effect=fail_at('innlogging og saldo')):
            result = live.submit_single(**args)
        self.assertEqual(result.status, 'skipped')
        self.assertNotIn('Sensitive', result.detail)
        def missing_balance(**kwargs):
            kwargs['phase'][0] = 'innlogging og saldo'
            raise BalanceCheckError('Innlogget saldo vises ikke på kampsiden.')
        with patch.object(live, '_submit_single', side_effect=missing_balance):
            result = live.submit_single(**args)
        self.assertEqual(result.status, 'skipped')
        self.assertIn('Innlogget saldo vises ikke', result.detail)
        with patch.object(live, '_submit_single', side_effect=fail_at('innsending')):
            result = live.submit_single(**args)
        self.assertEqual(result.status, 'unknown')
        self.assertIn('innsending', result.detail)
        with patch.object(live, '_submit_single', side_effect=fail_at('kupongens innsatsfelt')):
            result = live.submit_single(**args)
        self.assertEqual(result.status, 'unknown')
        self.assertIn('kupongens innsatsfelt', result.detail)
        with patch.object(live, '_submit_single', side_effect=CouponCheckError('Innsendingknappen ble ikke aktiv.')):
            result = live.submit_single(**args)
        self.assertEqual(result.status, 'skipped')
        self.assertIn('Innsendingknappen ble ikke aktiv', result.detail)

    def test_scan_requires_verified_balance_and_respects_interval(self):
        account = {'id': 'marathonbet', 'status': 'fresh', 'checks_passed': True,
                   'currency': 'EUR', 'amount': '100'}
        pick = SimpleNamespace(id='pick', fixture_id='fixture', selection='Home to win',
            home_team='Home', away_team='Away', bookmaker_id='marathonbet',
            market='Match result · 90 minutes', quote_source='marathonbet:public-api',
            quote_observed_at=self.now.isoformat(), kickoff=(self.now + timedelta(hours=2)).isoformat(), edge=.10,
            expires_at=(self.now + timedelta(minutes=30)).isoformat())
        quote = SimpleNamespace(fixture_id='fixture', outcome='home', market='h2h',
                                decimal_odds=2, observed_at=self.now)
        raw = MarathonQuote(id='marathon:42:1:1', event_id='marathon:42', league='Test',
            home_team='Home', away_team='Away', kickoff=self.now + timedelta(hours=2),
            market='1X2', selection='Home', decimal_odds=2, observed_at=self.now)
        with db.database() as connection:
            connection.execute('INSERT INTO marathonbet_quotes(id, payload) VALUES (?, ?)',
                               (raw.id, raw.model_dump_json()))
        with patch.object(bot, 'list_accounts', return_value=[account]), \
             patch.object(bot, 'get_recommendations', return_value=SimpleNamespace(recommendations=[pick])), \
             patch.object(bot, 'map_quotes', return_value=[quote]):
            result = bot.scan_once(self.now)
            self.assertEqual(result['events'][0]['stake_amount'], '10.00')
            self.assertEqual(result['events'][0]['currency'], 'EUR')
            self.assertEqual(result['events'][0]['event_id'], 'marathon:42')
            self.assertFalse(result['submission_enabled'])
            self.assertEqual(len(bot.scan_once(self.now + timedelta(minutes=1))['events']), 1)
            self.assertEqual(len(bot.scan_once(self.now + timedelta(minutes=11))['events']), 1)
            account['checks_passed'] = False
            self.assertFalse(bot.scan_once(self.now + timedelta(minutes=12))['account_ready'])

    def test_fresh_verified_nok_balance_is_accepted(self):
        account = {'id': 'marathonbet', 'status': 'fresh', 'checks_passed': True,
                   'currency': 'NOK', 'amount': '358.00', 'observed_at': self.now.isoformat()}
        with patch.object(bot, 'list_accounts', return_value=[account]):
            result = bot.status(self.now)
        self.assertTrue(result['account_ready'])
        self.assertEqual(result['kelly_fraction'], 1)
        self.assertEqual(result['max_stake_amount'], '100')
        self.assertEqual(result['currency'], 'NOK')
        self.assertIn('358.00 NOK', result['reason'])
        self.assertEqual(result['min_stake_amount'], '2.16')

    def test_scan_can_plan_direct_fixture_from_marathonbet_quote(self):
        raw = MarathonQuote(id='marathon:direct:1:1', event_id='marathon:direct', league='Test',
            home_team='New Home', away_team='New Away', kickoff=self.now + timedelta(hours=2),
            market='1X2', selection='New Away', decimal_odds=4,
            observed_at=self.now)
        fixtures = {}
        add_direct_fixtures(fixtures, [{'payload': raw.model_dump_json()}], datetime.fromisoformat)
        fixture_id = next(iter(fixtures))
        with db.database() as connection:
            connection.execute('INSERT INTO marathonbet_quotes(id, payload) VALUES (?, ?)',
                               (raw.id, raw.model_dump_json()))
        account = {'id': 'marathonbet', 'status': 'fresh', 'checks_passed': True,
                   'currency': 'NOK', 'amount': '358.00', 'observed_at': self.now.isoformat()}
        pick = SimpleNamespace(id='direct-pick', fixture_id=fixture_id,
            selection='New Away to win', home_team='New Home', away_team='New Away',
            bookmaker_id='marathonbet', market='Match result · 90 minutes',
            quote_source='marathonbet:public-api', quote_observed_at=self.now.isoformat(),
            kickoff=(self.now + timedelta(hours=2)).isoformat(), edge=.1,
            expires_at=(self.now + timedelta(minutes=5)).isoformat())
        with patch.object(bot, 'list_accounts', return_value=[account]), \
             patch.object(bot, 'get_recommendations', return_value=SimpleNamespace(recommendations=[pick])):
            result = bot.scan_once(self.now)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(result['events'][0]['fixture_id'], fixture_id)
        self.assertEqual(result['events'][0]['event_id'], 'marathon:direct')
        self.assertEqual(result['events'][0]['stake_amount'], '11.93')

    def test_nok_kelly_below_minimum_is_skipped_without_rounding_up(self):
        account = {'id': 'marathonbet', 'status': 'fresh', 'checks_passed': True,
                   'currency': 'NOK', 'amount': '358.00', 'observed_at': self.now.isoformat()}
        pick = SimpleNamespace(id='pick', fixture_id='fixture', selection='Home to win',
            home_team='Home', away_team='Away', bookmaker_id='marathonbet',
            market='Match result · 90 minutes', quote_source='marathonbet:public-api',
            quote_observed_at=self.now.isoformat(), kickoff=(self.now + timedelta(hours=2)).isoformat(),
            edge=.005, expires_at=(self.now + timedelta(minutes=30)).isoformat())
        quote = SimpleNamespace(fixture_id='fixture', outcome='home', market='h2h',
                                decimal_odds=2, observed_at=self.now)
        raw = MarathonQuote(id='marathon:42:1:1', event_id='marathon:42', league='Test',
            home_team='Home', away_team='Away', kickoff=self.now + timedelta(hours=2),
            market='1X2', selection='Home', decimal_odds=2, observed_at=self.now)
        with db.database() as connection:
            connection.execute('INSERT INTO marathonbet_quotes(id, payload) VALUES (?, ?)',
                               (raw.id, raw.model_dump_json()))
        with patch.object(bot, 'list_accounts', return_value=[account]), \
             patch.object(bot, 'get_recommendations', return_value=SimpleNamespace(recommendations=[pick])), \
             patch.object(bot, 'map_quotes', return_value=[quote]):
            result = bot.scan_once(self.now)
        self.assertEqual(result['events'], [])
        self.assertIn('2.16 NOK', result['last_result'])

    def test_provider_event_id_blocks_same_match_after_fixture_id_changes(self):
        with db.database() as connection:
            connection.execute('INSERT INTO fixtures(fixture_id, kickoff, home_team, away_team) VALUES (?, ?, ?, ?)',
                               ('replacement', (self.now + timedelta(hours=2)).isoformat(), 'Home', 'Away'))
            raw = MarathonQuote(id='marathon:42:1:1', event_id='marathon:42', league='Test',
                home_team='Home', away_team='Away', kickoff=self.now + timedelta(hours=2),
                market='1X2', selection='Home', decimal_odds=2, observed_at=self.now)
            connection.execute('INSERT INTO marathonbet_quotes(id, payload) VALUES (?, ?)',
                               (raw.id, raw.model_dump_json()))
        account = {'id': 'marathonbet', 'status': 'fresh', 'checks_passed': True,
                   'currency': 'NOK', 'amount': '358.00', 'observed_at': self.now.isoformat()}
        pick = SimpleNamespace(id='pick', fixture_id='fixture', selection='Home to win',
            home_team='Home', away_team='Away', bookmaker_id='marathonbet',
            market='Match result · 90 minutes', quote_source='marathonbet:public-api',
            quote_observed_at=self.now.isoformat(), kickoff=(self.now + timedelta(hours=2)).isoformat(),
            edge=.10, expires_at=(self.now + timedelta(minutes=30)).isoformat())
        feed = SimpleNamespace(recommendations=[pick])
        mapped = [SimpleNamespace(fixture_id='fixture', outcome='home', market='h2h',
                                  decimal_odds=2, observed_at=self.now)]
        with patch.object(bot, 'list_accounts', return_value=[account]), \
             patch.object(bot, 'get_recommendations', return_value=feed), \
             patch.object(bot, 'map_quotes', return_value=mapped):
            self.assertEqual(len(bot.scan_once(self.now)['events']), 1)
            pick.fixture_id = 'replacement'
            mapped[0].fixture_id = 'replacement'
            result = bot.scan_once(self.now + timedelta(minutes=11))
        self.assertEqual(len(result['events']), 1)

    def test_live_mode_records_one_attempt_and_never_retries(self):
        account = {'id': 'marathonbet', 'status': 'fresh', 'checks_passed': True,
                   'currency': 'NOK', 'amount': '358.00', 'observed_at': self.now.isoformat()}
        pick = SimpleNamespace(id='pick', fixture_id='fixture', selection='Home to win',
            home_team='Home', away_team='Away', bookmaker_id='marathonbet',
            market='Match result · 90 minutes', quote_source='marathonbet:public-api',
            quote_observed_at=self.now.isoformat(), kickoff=(self.now + timedelta(hours=2)).isoformat(),
            edge=.10, expires_at=(self.now + timedelta(minutes=30)).isoformat(),
            bookmaker_url='https://new.marathonbet.com/en/betting/event/football/test/home-vs-away')
        quote = SimpleNamespace(fixture_id='fixture', outcome='home', market='h2h',
                                decimal_odds=2, observed_at=self.now)
        raw = MarathonQuote(id='marathon:42:1:1', event_id='marathon:42', league='Test',
            home_team='Home', away_team='Away', kickoff=self.now + timedelta(hours=2),
            market='1X2', selection='Home', decimal_odds=2, observed_at=self.now)
        with db.database() as connection:
            connection.execute('INSERT INTO marathonbet_quotes(id, payload) VALUES (?, ?)',
                               (raw.id, raw.model_dump_json()))
        with patch.dict(os.environ, {'MARATHONBET_BOT_LIVE_ENABLED': 'true',
                                     'MARATHONBET_BOT_ONE_CLICK_DISABLED_CONFIRMED': 'true'}), \
             patch.object(bot, 'list_accounts', return_value=[account]), \
             patch.object(bot, 'get_recommendations', return_value=SimpleNamespace(recommendations=[pick])), \
             patch.object(bot, 'map_quotes', return_value=[quote]), \
             patch.object(bot, 'submit_single', return_value=Placement('unknown', 'Sjekk spillhistorikk')) as submit:
            result = bot.scan_once(self.now)
            self.assertTrue(result['submission_enabled'])
            self.assertEqual(result['events'][0]['status'], 'unknown')
            bot.scan_once(self.now + timedelta(minutes=11))
            submit.assert_called_once()

    def test_unknown_attempt_pauses_new_live_orders(self):
        with db.database() as connection:
            connection.execute('''INSERT INTO marathonbet_bot_events
                (created_at, recommendation_id, fixture_id, event_id, selection, decimal_odds,
                 edge, bankroll_amount, stake_amount, currency, status, detail)
                VALUES (?, 'earlier', 'earlier-fixture', 'marathon:earlier', 'Other to win',
                        2, .1, '358.00', '3.00', 'NOK', 'unknown', 'Sjekk historikk')''',
                (self.now.isoformat(),))
        account = {'id': 'marathonbet', 'status': 'fresh', 'checks_passed': True,
                   'currency': 'NOK', 'amount': '358.00', 'observed_at': self.now.isoformat()}
        with patch.dict(os.environ, {'MARATHONBET_BOT_LIVE_ENABLED': 'true',
                                     'MARATHONBET_BOT_ONE_CLICK_DISABLED_CONFIRMED': 'true'}), \
             patch.object(bot, 'list_accounts', return_value=[account]), \
             patch.object(bot, 'get_recommendations') as recommendations, \
             patch.object(bot, 'submit_single') as submit:
            result = bot.scan_once(self.now + timedelta(minutes=11))
        self.assertTrue(result['needs_reconciliation'])
        self.assertEqual(len(result['events']), 1)
        self.assertIn('sperret', result['last_result'])
        recommendations.assert_not_called()
        submit.assert_not_called()
        request = Request({'type': 'http', 'client': ('testclient', 1234), 'headers': []})
        with patch.dict(os.environ, {'MARATHONBET_BOT_LIVE_ENABLED': 'true',
                                     'MARATHONBET_BOT_ONE_CLICK_DISABLED_CONFIRMED': 'true'}), \
             patch.object(bot, 'list_accounts', return_value=[account]):
            resolved = bot.reconcile_event(request, result['events'][0]['id'],
                                           bot.Reconciliation(result='not_placed'))
        self.assertFalse(resolved['needs_reconciliation'])
        self.assertEqual(resolved['events'][0]['status'], 'reconciled_not_placed')
        self.assertIn('Sjekk historikk', resolved['events'][0]['detail'])
        self.assertIn('Brukeren bekreftet', resolved['events'][0]['detail'])


if __name__ == '__main__':
    unittest.main()
