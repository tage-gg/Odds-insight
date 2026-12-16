import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from backend.tests import legacy_monitor as monitor_module


class MonitorProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_finished_sources_are_visible_while_betway_is_pending(self):
        betway_started = asyncio.Event()
        release_betway = asyncio.Event()

        async def slow_betway():
            betway_started.set()
            await release_betway.wait()

        monitor = monitor_module.Monitor()
        providers = (monitor_module.reddice, monitor_module.marathonbet,
                     monitor_module.betinasia, monitor_module.norsk_tipping,
                     monitor_module.coolbet, monitor_module.polymarket,
                     monitor_module.pinnacle)
        patches = [patch.object(provider, 'refresh', new_callable=AsyncMock) for provider in providers]
        with patch.object(monitor_module.betway, 'refresh', side_effect=slow_betway), \
                patch.object(monitor, 'scan_bot', new_callable=AsyncMock):
            for item in patches:
                item.start()
            task = asyncio.create_task(monitor.run())
            try:
                await asyncio.wait_for(betway_started.wait(), 1)
                for _ in range(100):
                    if len(monitor.successful_sources) == len(providers):
                        break
                    await asyncio.sleep(0.001)
                status = monitor.status()
                self.assertTrue(status['refreshing'])
                self.assertEqual(status['pending_sources'], ['Betway'])
                self.assertEqual(len(status['successful_sources']), len(providers))
                release_betway.set()
                for _ in range(100):
                    if monitor.last_completed_at:
                        break
                    await asyncio.sleep(0.001)
                self.assertIn('Betway', monitor.successful_sources)
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                for item in patches:
                    item.stop()
