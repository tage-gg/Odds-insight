import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import httpx

from backend.app.providers.betfair import catalogue

NOW = datetime(2026, 9, 30, 12, tzinfo=timezone.utc)
META = {'1.100': dict(home='Home', away='Away', league='League', kickoff=NOW+timedelta(hours=2),
                     selections={1: 'Home', 2: 'Away', 3: 'Uavgjort'})}


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_catalogue_maps_names_not_runner_order(self):
        payload = [{'marketId': '1.100', 'event': {'name': 'Home v Away'},
                    'marketStartTime': META['1.100']['kickoff'].isoformat(),
                    'runners': [{'selectionId': i, 'runnerName': name} for i,name in [(3,'The Draw'),(2,'Away'),(1,'Home')]]}]
        response = httpx.Response(200, json=payload, request=httpx.Request('POST','https://example.com'))
        with patch('httpx.AsyncClient.post', AsyncMock(return_value=response)), patch('backend.app.providers.betfair.utcnow', return_value=NOW):
            self.assertEqual((await catalogue('key','token'))['1.100']['selections'], META['1.100']['selections'])
