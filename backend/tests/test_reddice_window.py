import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from backend.app import account_window
from backend.app.session_checks import AccountChecks


class RedDiceWindow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(account_window, 'DATA_DIR', Path(folder)))
        driver = self.enterContext(patch('playwright.async_api.async_playwright')).return_value.__aenter__.return_value
        self.driver = driver
        driver.webkit.executable_path = __file__
        self.page = MagicMock(url='https://reddice.com/no/logg-inn')
        self.page.goto = AsyncMock()
        self.page.goto.return_value.status = 200
        self.page.is_closed.return_value = False
        self.context = MagicMock(pages=[self.page], close=AsyncMock())
        driver.webkit.launch_persistent_context = AsyncMock(return_value=self.context)

    async def test_empty_window_releases_lock_and_reports_main_request(self):
        from playwright.async_api import Error
        self.page.url = 'about:blank'
        self.page.wait_for_url = AsyncMock(side_effect=Error('Timeout'))
        async def fail(*args, **kwargs):
            callback = self.page.on.call_args.args[1]
            callback(MagicMock(frame=self.page.main_frame, failure='The network connection was lost. token=secret'))
            raise Error('unknown')
        self.page.goto.side_effect = fail
        checks = AccountChecks()
        checks.start('reddice')
        await checks.tasks['reddice']
        message = checks.status('reddice')['message']
        self.assertIn('about:blank', message)
        self.assertIn('nettverksforbindelsen ble brutt', message)
        self.assertNotIn('secret', message)
        self.assertFalse(checks.window.locked())
        self.context.close.assert_awaited_once()

    def test_safari_only_opens_fixed_address_for_local_origin(self):
        from backend.app.main import app, monitor
        from fastapi.testclient import TestClient
        with patch.object(monitor, 'rows', {'reddice': {}}), patch('backend.app.main.sys') as system, \
                patch('backend.app.main.subprocess.run') as launch:
            system.platform = 'darwin'
            client = TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 5001))
            path = '/api/sources/reddice/safari?url=https://example.org'
            self.assertEqual(client.post(path, headers={'origin':'https://example.org'}).status_code, 403)
            launch.assert_not_called()
            self.assertEqual(client.post(path, headers={'origin':'http://127.0.0.1:8000'}).status_code, 200)
            self.assertEqual(launch.call_args.args[0], ['/usr/bin/open', '-b', 'com.apple.Safari',
                                                       'https://reddice.com/no/logg-inn'])

    async def test_wait_for_balance(self):
        with patch.object(account_window, 'inspect_account', side_effect=[(None, None), ('12.50', 'NOK')]), \
                patch('asyncio.sleep', new_callable=AsyncMock):
            self.assertEqual(await account_window.check('reddice'), ('12.50', 'NOK'))
        self.context.close.assert_awaited_once()

    async def test_manual_navigation_after_network_error(self):
        from playwright.async_api import Error
        self.page.goto.side_effect = Error('net::ERR_HTTP2_PROTOCOL_ERROR https://example.org/?token=secret')
        messages = []
        with patch.object(account_window, 'inspect_account', side_effect=[None, ('12.50', 'NOK')]), \
                patch('asyncio.sleep', new_callable=AsyncMock):
            result = await account_window.check('reddice', on_status=messages.append)
        self.assertEqual(result, ('12.50', 'NOK'))
        self.assertIn('WebKit', messages[0])
        self.assertIn('ERR_HTTP2_PROTOCOL_ERROR', messages[0])
        self.assertNotIn('secret', messages[0])
        self.page.goto.assert_awaited_once()

    async def test_close_preserves_navigation_error(self):
        from playwright.async_api import Error
        self.page.goto.side_effect = Error('Timeout 30000ms exceeded')
        self.page.is_closed.side_effect = [False, True]
        checks = AccountChecks()
        checks.start('reddice')
        await checks.tasks['reddice']
        self.assertIn('tidsavbrudd', checks.status('reddice')['message'])
        self.context.close.assert_awaited_once()

    async def test_forbidden_visible_in_status(self):
        self.page.goto.return_value.status = 403
        checks = AccountChecks()
        checks.start('reddice')
        await checks.tasks['reddice']
        self.assertIn('HTTP 403', checks.status('reddice')['message'])
        self.context.close.assert_awaited_once()

    async def test_launch_failure_uses_separate_chromium_profile(self):
        from playwright.async_api import Error
        self.driver.webkit.launch_persistent_context.side_effect = Error('closed')
        self.driver.chromium.executable_path = __file__
        launch = self.driver.chromium.launch_persistent_context = AsyncMock(return_value=self.context)
        self.page.is_closed.return_value = True
        self.assertIsNone(await account_window.check('reddice'))
        self.assertEqual(Path(launch.await_args.args[0]).name, 'profile')

    async def test_other_balance_fields(self):
        def field(value):
            return MagicMock(count=AsyncMock(return_value=1), is_visible=AsyncMock(return_value=True),
                             inner_text=AsyncMock(return_value=value))
        for key, value, expected in [('norsk_tipping', '12,50 kr', ('12.50','NOK')),
                                     ('polymarket', 'Cash $12.50', ('12.50','USD')),
                                     ('marathonbet', '12.50 EUR', ('12.50','EUR'))]:
            config = account_window.WEB[key]
            page = MagicMock(url=config['url'])
            page.get_by_role.return_value = field(value)
            fields = {config['selector']:value, config['currency_selector']:'Saldo: 12 kroner og 50 øre',
                      '[data-test="balance-content"] [data-test="title--main"]':'Available balance'}
            page.locator.side_effect = lambda selector: field(fields.get(selector, ''))
            self.assertEqual(await account_window.inspect_account(key, page, config), expected)
