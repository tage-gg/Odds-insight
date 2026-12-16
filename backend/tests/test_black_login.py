import asyncio
import tempfile
import unittest
from pathlib import Path
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from backend.app.black_login import login, observe_login
from backend.app.providers import betinasia


class Emitter:
    def __init__(self, url):
        self.url = url
        self.handlers = {}

    def on(self, name, fn):
        self.handlers[name] = fn

    def remove_listener(self, name, fn):
        self.handlers.pop(name)

    def emit(self, name, value):
        if name in self.handlers:
            self.handlers[name](value)


class LoginTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_synced_first_party_stream(self):
        page = Emitter(betinasia.URL)
        ready = asyncio.get_running_loop().create_future()
        observe_login(page, ready)
        for url in ('wss://other.example/cpricefeed/?token=fake',betinasia.WS_URL+'?token=demo-public'):
            socket = Emitter(url)
            page.emit('websocket',socket)
            socket.emit('framereceived','[["synced"]]')
            self.assertFalse(ready.done())
        socket = Emitter(betinasia.WS_URL+'?token=failed')
        page.emit('websocket',socket)
        socket.emit('framereceived','[["error"],["synced"]]')
        socket.emit('framereceived','[["synced"]]')
        self.assertFalse(ready.done())
        page.url = 'https://other.example/'
        page.emit('websocket',socket)
        socket.emit('framereceived','[["synced"]]')
        self.assertFalse(ready.done())

    async def test_login_and_cancel(self):
        for cancel in (True,False):
            with self.subTest(cancel=cancel), tempfile.TemporaryDirectory() as directory, patch.object(
                    betinasia,'TOKEN_FILE',Path(directory)/'session'), patch(
                    'playwright.async_api.async_playwright') as driver, patch('builtins.print') as output:
                betinasia.save_session_token('previous')
                browser = MagicMock()
                browser.close = AsyncMock()
                chromium = driver.return_value.__aenter__.return_value.chromium
                chromium.launch = AsyncMock(return_value=browser)
                context = Emitter('')
                browser.new_context = AsyncMock(return_value=context)
                page = Emitter(betinasia.URL)
                context.pages = [page]
                async def new_page():
                    context.emit('page',page)
                    return page
                context.new_page = new_page

                async def navigate(*args,**kwargs):
                    if cancel:
                        context.pages.clear()
                        return
                    socket = Emitter(betinasia.WS_URL+'?token=private-test')
                    page.emit('websocket',socket)
                    socket.emit('framereceived','[["synced"]]')
                page.goto = navigate
                self.assertEqual(await login(),not cancel)
                self.assertEqual(betinasia.session_token(),'previous' if cancel else 'private-test')
                self.assertNotIn('private-test',str(output.call_args_list))
                browser.close.assert_awaited_once()

    async def test_funds_only_when_unambiguous_eur(self):
        from backend.app.black_login import read_funds
        page = MagicMock(url=betinasia.URL)
        funds = page.locator.return_value.filter.return_value
        funds.is_visible = AsyncMock(return_value=True)
        link = funds.locator.return_value.get_by_role.return_value
        link.count = AsyncMock(return_value=1)
        link.inner_text = AsyncMock(return_value='€ 50.19')
        self.assertEqual(await read_funds(page), '50.19')
        link.inner_text.return_value = '$50.19'
        self.assertIsNone(await read_funds(page))
        link.count.return_value = 2
        self.assertIsNone(await read_funds(page))

    async def test_auth_errors_do_not_confuse_network_failures(self):
        from websockets.exceptions import InvalidStatus
        from types import SimpleNamespace
        with patch.object(betinasia, 'session_token', return_value='local-example'):
            for code in (401,403,429,502):
                error = InvalidStatus(SimpleNamespace(status_code=code))
                with patch.object(betinasia, '_snapshot', side_effect=error), self.assertRaises(RuntimeError) as result:
                    await betinasia.fetch_quotes()
                self.assertEqual(isinstance(result.exception,betinasia.LoginRequired),code in (401,403))
        with self.assertRaises(betinasia.LoginRequired):
            betinasia.PriceStream().apply([['error','session_expired']])

    async def test_missing_session_one_window_while_other_sources_run(self):
        from backend.app.monitor import Monitor
        from types import SimpleNamespace
        monitor = Monitor()
        monitor.interval = .02
        other = AsyncMock(return_value=([],0))
        release = asyncio.Event()
        async def signin(callback):
            await release.wait()
            return False
        with patch('backend.app.monitor.sources',return_value={
                'betinasia':('BLACK',betinasia),'other':('Other',SimpleNamespace(fetch_quotes=other))}), \
                patch.object(betinasia,'session_token',return_value=''), \
                patch('backend.app.black_login.login',side_effect=signin) as window:
            await monitor.start()
            try:
                async with asyncio.timeout(2):
                    while other.await_count<2:
                        await asyncio.sleep(.005)
                    self.assertTrue(monitor.logging_in)
                    self.assertTrue(monitor.request_login())
                    window.assert_awaited_once()
                    release.set()
                    await monitor.login_task
                    while other.await_count<4:
                        await asyncio.sleep(.005)
                    window.assert_awaited_once()
                    self.assertEqual(monitor.rows['betinasia']['state'],'Error')
                    release.clear()
                    self.assertTrue(monitor.request_login())
                    await asyncio.sleep(0)
                    self.assertEqual(window.await_count,2)
                    task = monitor.login_task
            finally:
                await monitor.stop()
            self.assertTrue(task.cancelled())

    async def test_renewed_session_checked_again_without_browser_loop(self):
        from backend.app.monitor import Monitor, now
        from types import SimpleNamespace
        monitor = Monitor()
        monitor.interval = .02
        quote = SimpleNamespace(observed_at=now(),kickoff=now()+timedelta(hours=1),market='other')
        calls = AsyncMock(side_effect=[betinasia.LoginRequired(),([quote],0),OSError()])
        async def signin(callback):
            callback('10.12')
            return True
        with patch('backend.app.monitor.sources',return_value={
                'betinasia':('BLACK',SimpleNamespace(fetch_quotes=calls))}), \
                patch('backend.app.black_login.login',side_effect=signin) as window:
            await monitor.start()
            try:
                async with asyncio.timeout(2):
                    while monitor.rows['betinasia']['state']!='Running':
                        await asyncio.sleep(.001)
                    self.assertEqual(monitor.black_funds['amount'],'10.12')
                    self.assertNotIn('amount',str(monitor.status()))
                    while calls.await_count<3:
                        await asyncio.sleep(.001)
                    window.assert_awaited_once()
            finally:
                await monitor.stop()
