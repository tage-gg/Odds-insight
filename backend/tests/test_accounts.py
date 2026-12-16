import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import database as db
from backend.app.accounts import ACCOUNTS, list_accounts, parse_amount, record_error, router, save_balance
from backend.app.account_sync import (BalanceCheckError, BETINASIA_FUNDS_CONFIG,
                                      BETWAY_CASH_CONFIG,
                                      MARATHON_AVAILABLE_CONFIG, POLYMARKET_CASH_CONFIG,
                                      parse_norsk_tipping_saldo, parse_norsk_tipping_visible_saldo,
                                      read_balance, valid_url,
                                      wait_for_balance_after_login)


class AmountTests(unittest.TestCase):
    def test_expired_login_can_be_completed_in_open_browser(self):
        page, stop_event = Mock(), Mock()
        stop_event.is_set.return_value = False
        with patch('backend.app.account_sync.read_balance', side_effect=[BalanceCheckError('Utlogget'), '42.00']) as reader:
            self.assertEqual(wait_for_balance_after_login(page, 'norsk_tipping', {}, stop_event), '42.00')
        self.assertEqual(reader.call_count, 2)
        page.wait_for_timeout.assert_called_once_with(5000)
        stop_event.is_set.return_value = True
        with patch('backend.app.account_sync.read_balance', side_effect=BalanceCheckError('Utlogget')):
            with self.assertRaisesRegex(BalanceCheckError, 'Siste kontroll: Utlogget'):
                wait_for_balance_after_login(page, 'norsk_tipping', {}, stop_event)

    def test_norsk_tipping_visible_and_spoken_balance_must_agree(self):
        self.assertEqual(parse_norsk_tipping_saldo('50,66\xa0kr', 'Saldo: 50 kroner og 66\xa0 øre'), '50.66')
        self.assertEqual(parse_norsk_tipping_saldo('1 234,05 kr', 'Saldo: 1 234 kroner og 5 øre'), '1234.05')
        for value, speech in [('50,66 kr', 'Saldo: 50 kroner og 67 øre'),
                              ('50,66 kr', 'Saldo: 50 USD'),
                              ('50,66 EUR', 'Saldo: 50 kroner og 66 øre')]:
            with self.subTest(value=value, speech=speech), self.assertRaises(BalanceCheckError):
                parse_norsk_tipping_saldo(value, speech)

    def test_norsk_tipping_already_visible_balance_without_reveal_button(self):
        self.assertEqual(parse_norsk_tipping_visible_saldo('Saldo\n85,66 kr'), '85.66')
        with self.assertRaises(BalanceCheckError):
            parse_norsk_tipping_visible_saldo('Saldo\n85,66 kr\nBonus 10,00 kr')
        page = Mock(url='https://www.norsk-tipping.no/sport/oddsen')
        heading, logout, section = Mock(), Mock(), Mock()
        heading.is_visible.return_value = True
        heading.count.return_value = 1
        heading.locator.return_value.inner_text.return_value = 'Saldo\n85,66 kr\nOverfør penger'
        logout.count.return_value = 1
        logout.is_visible.return_value = True
        page.get_by_role.side_effect = [heading, logout]
        page.locator.return_value = section
        section.count.return_value = 1
        section.locator.return_value.count.return_value = 0
        self.assertEqual(read_balance(page, 'norsk_tipping', {'adapter': 'norsk_tipping_saldo_v1'}), '85.66')
        section.locator.return_value.click.assert_not_called()

    def test_explicit_locales_and_zero(self):
        for text, decimal, group, expected in [
            ('1 234,56 NOK', ',', ' ', '1234.56'),
            ('€1,234.56', '.', ',', '1234.56'),
            ('1.234,56 EUR', ',', '.', '1234.56'),
            ('USDC 5.25', '.', '', '5.25'), ('0', '.', '', '0'), ('0.123456 USDC', '.', '', '0.123456'),
        ]:
            self.assertEqual(parse_amount(text, decimal, group), expected)

    def test_reject_ambiguous_invalid_or_multiple_balances(self):
        for text in ['-1', 'NaN', 'Infinity', '1,23.00', '10 EUR 20 EUR',
                     'Available 10 Bonus 20', '1e5', '', '1/2', '1.1234567']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_amount(text)

    def test_domain_validation_and_duplicate_selector(self):
        self.assertTrue(valid_url('coolbet', 'https://www.coolbet.com/account'))
        for url in ['https://coolbet.com.evil.com', 'http://coolbet.com', 'https://a@coolbet.com', 'https://coolbet.com:9000']:
            self.assertFalse(valid_url('coolbet', url))
        page = Mock(url='https://coolbet.com/')
        page.locator.return_value.count.return_value = 2
        with self.assertRaises(ValueError):
            read_balance(page, 'coolbet', {'selector': '.balance', 'decimal': '.', 'group': ',', 'currency': 'EUR', 'authenticated_selector': '.logout', 'currency_selector': '.currency'})
        page.locator.return_value.count.return_value = 1
        page.locator.return_value.inner_text.return_value = '0 EUR'
        self.assertEqual(read_balance(page, 'coolbet', {'selector': '.balance', 'decimal': '.', 'group': ',', 'currency': 'EUR', 'authenticated_selector': '.logout', 'currency_selector': '.currency'}), '0')

    def test_verification_rejects_expired_session_currency_mismatch_and_old_config(self):
        config = {'selector': '.balance', 'decimal': '.', 'group': ',', 'currency': 'EUR',
                  'authenticated_selector': '.logout', 'currency_selector': '.currency'}
        page = Mock(url='https://coolbet.com/')
        fields = {key: Mock() for key in ['.balance', '.logout', '.currency']}
        for field in fields.values():
            field.count.return_value = 1
        page.locator.side_effect = fields.__getitem__
        fields['.balance'].inner_text.return_value = '123.45'
        fields['.currency'].inner_text.return_value = 'EUR'
        self.assertEqual(read_balance(page, 'coolbet', config), '123.45')
        fields['.balance'].inner_text.return_value = '123.45 USD'
        with self.assertRaises(ValueError):
            read_balance(page, 'coolbet', config)
        fields['.balance'].inner_text.return_value = '123.45'
        for currency in ['NOK', '$', 'kr', 'EUR USD', '']:
            fields['.currency'].inner_text.return_value = currency
            with self.subTest(currency=currency), self.assertRaises(ValueError):
                read_balance(page, 'coolbet', config)
        fields['.currency'].inner_text.return_value = 'EUR'
        fields['.logout'].wait_for.side_effect = TimeoutError()
        with self.assertRaises(BalanceCheckError):
            read_balance(page, 'coolbet', config)
        with self.assertRaises(ValueError):
            read_balance(page, 'coolbet', {'selector': '.balance'})

    def test_marathon_reads_available_not_header_balance(self):
        config = dict(MARATHON_AVAILABLE_CONFIG)
        page = Mock(url=config['url'])
        label_selector = '[data-test="balance-content"] [data-test="title--main"]'
        fields = {selector: Mock() for selector in [config['selector'], config['authenticated_selector'], config['currency_selector'], label_selector]}
        page.locator.side_effect = fields.__getitem__
        for field in fields.values():
            field.count.return_value = 1
        fields[config['selector']].is_visible.return_value = False
        fields[config['selector']].inner_text.return_value = '50.00 NOK'
        fields[config['currency_selector']].inner_text.return_value = '108.00 NOK'
        fields[label_selector].inner_text.return_value = 'Available balance'
        page.get_by_role.return_value.count.return_value = 1
        self.assertEqual(read_balance(page, 'marathonbet', config), '50.00')
        page.get_by_role.return_value.click.assert_called_once()
        fields[label_selector].inner_text.return_value = 'Unsettled Bets'
        with self.assertRaises(ValueError):
            read_balance(page, 'marathonbet', config)

    def test_betinasia_reads_funds_and_rejects_other_currency(self):
        config = {**BETINASIA_FUNDS_CONFIG, 'account_name': 'test-user'}
        page = Mock(url=config['url'])
        funds = Mock()
        visibility_checks = iter([False])
        funds.is_visible.side_effect = lambda: next(visibility_checks, True)
        funds.count.return_value = 1
        funds_link = Mock()
        funds_link.count.return_value = 1
        funds_link.inner_text.return_value = '50.19'
        funds_row = funds.locator.return_value
        rendered_name = ['€50.19']
        funds_row.get_by_role.side_effect = lambda role, name=None: (
            funds_link if name is None or name.search(rendered_name[0]) else missing_euro
        )
        missing_euro = Mock()
        missing_euro.count.return_value = 0
        account_menu = Mock()
        account_menu.count.return_value = 1
        account_menu.inner_text.return_value = 'test-user'
        def locate(selector):
            result = Mock()
            result.filter.side_effect = lambda has_text: funds if selector == 'label' else account_menu
            return result
        page.locator.side_effect = locate
        page.get_by_text.return_value = account_menu
        page.get_by_role.return_value.is_visible.return_value = True
        self.assertEqual(read_balance(page, 'betinasia', config), '50.19')
        page.get_by_text.assert_called_with('test-user', exact=True)
        account_menu.click.assert_called_once()
        funds_link.inner_text.return_value = '$50.19'
        rendered_name[0] = '$50.19'
        with self.assertRaises(BalanceCheckError):
            read_balance(page, 'betinasia', config)
        funds_link.inner_text.return_value = '50.19'
        funds_row.get_by_role.side_effect = lambda role, name=None: funds_link if name is None else missing_euro
        with self.assertRaises(BalanceCheckError):
            read_balance(page, 'betinasia', config)

    def test_polymarket_reads_cash_not_portfolio(self):
        page = Mock(url=POLYMARKET_CASH_CONFIG['url'])
        menu, cash = Mock(), Mock()
        menu.is_visible.return_value = True
        cash.count.return_value = 1
        cash.inner_text.return_value = 'Cash $1,234.50'
        page.get_by_role.side_effect = lambda role, name, exact=False: menu if role == 'button' else cash
        self.assertEqual(read_balance(page, 'polymarket', POLYMARKET_CASH_CONFIG), '1234.50')
        cash.inner_text.return_value = 'Portfolio $1,234.50'
        with self.assertRaises(BalanceCheckError):
            read_balance(page, 'polymarket', POLYMARKET_CASH_CONFIG)

    def test_betway_reads_cash_with_euro_and_signed_in_avatar(self):
        page = Mock(url=BETWAY_CASH_CONFIG['url'])
        selectors = {key: Mock() for key in [BETWAY_CASH_CONFIG['selector'],
                    BETWAY_CASH_CONFIG['authenticated_selector'], '[data-testid="cash"]']}
        page.locator.side_effect = selectors.__getitem__
        for field in selectors.values():
            field.count.return_value = 1
        selectors[BETWAY_CASH_CONFIG['selector']].is_visible.return_value = True
        selectors[BETWAY_CASH_CONFIG['selector']].inner_text.return_value = '€10.25'
        selectors['[data-testid="cash"]'].inner_text.return_value = 'Cash'
        self.assertEqual(read_balance(page, 'betway', BETWAY_CASH_CONFIG), '10.25')
        selectors[BETWAY_CASH_CONFIG['selector']].inner_text.return_value = '10.25'
        with self.assertRaises(ValueError):
            read_balance(page, 'betway', BETWAY_CASH_CONFIG)



class AccountTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patch = patch.object(db, 'DATABASE_PATH', Path(self.temp.name) / 'test.db')
        self.patch.start()
        self.addCleanup(self.patch.stop)
        db.initialize_database()

    def test_all_accounts_unknown_and_zero_distinct(self):
        rows = list_accounts()
        self.assertEqual({r['id'] for r in rows}, set(ACCOUNTS))
        self.assertTrue(all(r['amount'] is None and r['status'] == 'not_connected' for r in rows))
        save_balance('coolbet', '0', 'NOK', 'manual')
        row = next(r for r in list_accounts() if r['id'] == 'coolbet')
        self.assertEqual((row['amount'], row['currency'], row['status']), ('0', 'NOK', 'fresh'))

    def test_failure_retains_snapshot_and_recovery_clears_error(self):
        save_balance('betway', '123.45', 'EUR', 'browser')
        record_error('betway')
        row = next(r for r in list_accounts() if r['id'] == 'betway')
        self.assertEqual((row['amount'], row['status']), ('123.45', 'error'))
        save_balance('betway', '100', 'EUR', 'browser')
        now = datetime.now(timezone.utc) + timedelta(minutes=6)
        row = next(r for r in list_accounts(now) if r['id'] == 'betway')
        self.assertEqual((row['amount'], row['status'], row['error']), ('100', 'stale', None))

    def test_checks_expire_fail_and_are_never_attached_to_manual_amounts(self):
        save_balance('coolbet', '10', 'EUR', 'browser', checks_passed=True)
        current = lambda now=None: next(r for r in list_accounts(now) if r['id'] == 'coolbet')
        self.assertTrue(current()['checks_passed'])
        self.assertFalse(current(datetime.now(timezone.utc) + timedelta(minutes=6))['checks_passed'])
        record_error('coolbet')
        self.assertFalse(current()['checks_passed'])
        save_balance('coolbet', '10', 'EUR', 'manual', checks_passed=True)
        self.assertFalse(current()['checks_passed'])

    def test_api_has_no_secrets_and_disallows_remote_access(self):
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        response = client.get('/api/accounts')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertNotIn('selector', response.text)
        from starlette.requests import Request
        from fastapi import HTTPException, Response
        from backend.app.accounts import accounts
        with self.assertRaises(HTTPException) as error:
            accounts(Request({'type': 'http', 'client': ('192.168.1.2', 12)}), Response())
        self.assertEqual(error.exception.status_code, 403)
