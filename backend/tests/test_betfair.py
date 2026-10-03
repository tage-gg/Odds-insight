import asyncio
import copy
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import ValidationError

from backend.app import database as db
from backend.app.betfair import BetfairStream, save, invalidate
from backend.app.providers.betfair import MarketCache, catalogue, stream_once
from backend.app.providers.reddice import ReddiceQuote
from backend.app.recommendations import get_recommendations
from backend.app.target_quotes import TargetQuote
from backend.app.service import _insert_rows

NOW = datetime(2026, 9, 30, 12, tzinfo=timezone.utc)
META = {'1.100': dict(home='Home', away='Away', league='League', kickoff=NOW+timedelta(hours=2),
                     selections={1: 'Home', 2: 'Away', 3: 'Uavgjort'})}
IMAGE = {'op': 'mcm', 'id': 2, 'ct': 'SUB_IMAGE', 'pt': int(NOW.timestamp()*1000), 'mc': [
    {'id': '1.100', 'img': True, 'marketDefinition': {'status': 'OPEN', 'inPlay': False,
        'marketType': 'MATCH_ODDS', 'eventTypeId': '1', 'bettingType': 'ODDS',
        'marketTime': META['1.100']['kickoff'].isoformat(),
        'runners': [{'id': i, 'status': 'ACTIVE'} for i in (1,2,3)]},
     'rc': [{'id': i, 'batb': [[0,p,10]]} for i,p in [(1,2.),(2,4.),(3,3.4)]]}]}


def delta(change, seconds=1):
    return dict(op='mcm', id=2, pt=int((NOW+timedelta(seconds=seconds)).timestamp()*1000), mc=[dict(id='1.100', **change)])


class CacheTests(unittest.TestCase):
    def test_image_delta_heartbeat_and_deletion(self):
        cache = MarketCache(META)
        self.assertEqual(len(cache.apply(IMAGE, NOW)), 3)
        quotes = cache.apply(delta({'rc': [{'id': 1, 'batb': [[0,2.1,20]]}]}), NOW+timedelta(seconds=1))
        self.assertEqual(next(q.decimal_odds for q in quotes if q.selection=='Home'), 2.1)
        self.assertEqual(len({q.observed_at for q in quotes}), 1)
        beat = dict(op='mcm', id=2, ct='HEARTBEAT', pt=int((NOW+timedelta(seconds=2)).timestamp()*1000))
        self.assertEqual(len(cache.apply(beat, NOW+timedelta(seconds=2))), 3)
        self.assertEqual(cache.apply(delta({'rc': [{'id': 1, 'batb': [[0,2.1,0]]}]}, 3), NOW+timedelta(seconds=3)), [])

    def test_suspension_live_closed_removed_and_changed_start(self):
        for definition in [{'status': 'SUSPENDED'}, {'status': 'CLOSED'}, {'inPlay': True},
                           {'marketType': 'HALF_TIME'}, {'marketTime': (NOW-timedelta(seconds=1)).isoformat()},
                           {'runners': [{'id': 1, 'status': 'REMOVED'}]}]:
            cache = MarketCache(META)
            cache.apply(IMAGE, NOW)
            self.assertEqual(cache.apply(delta({'marketDefinition': definition}), NOW+timedelta(seconds=1)), [])

    def test_delayed_stream_is_not_treated_as_live(self):
        with self.assertRaisesRegex(RuntimeError, 'Live Application Key'):
            MarketCache(META).apply(dict(IMAGE, conflateMs=180000), NOW)

    def test_images_reset_ladders_and_connection_requires_image(self):
        cache = MarketCache(META)
        self.assertIsNone(cache.apply(delta({}), NOW+timedelta(seconds=1)))
        cache = MarketCache(META)
        cache.apply(IMAGE, NOW)
        self.assertEqual(cache.apply(delta({'img': True}), NOW+timedelta(seconds=1)), [])
        image = copy.deepcopy(IMAGE)
        image['mc'] = []
        cache = MarketCache(META)
        cache.apply(IMAGE, NOW)
        self.assertEqual(cache.apply(image, NOW), [])

    def test_reject_stale_future_unreliable_and_segmented_messages(self):
        for update in [{'pt': int((NOW-timedelta(seconds=30)).timestamp()*1000)},
                       {'pt': int((NOW+timedelta(seconds=1)).timestamp()*1000)},
                       {'status': 503}, {'segmentType': 'SEG_START'}]:
            with self.assertRaises(ValueError):
                MarketCache(META).apply(dict(IMAGE, **update), NOW)


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_credentials_no_network(self):
        with patch.dict(os.environ, {'BETFAIR_APP_KEY':'', 'BETFAIR_SESSION_TOKEN':''}), patch(
                'backend.app.providers.betfair.catalogue', AsyncMock()) as fetch:
            with self.assertRaisesRegex(RuntimeError, 'BETFAIR_APP_KEY'):
                await stream_once(lambda q: None)
            fetch.assert_not_awaited()

    async def test_catalogue_maps_names_not_runner_order(self):
        payload = [{'marketId': '1.100', 'event': {'name': 'Home v Away'},
                    'marketStartTime': META['1.100']['kickoff'].isoformat(),
                    'runners': [{'selectionId': i, 'runnerName': name} for i,name in [(3,'The Draw'),(2,'Away'),(1,'Home')]]}]
        response = httpx.Response(200, json=payload, request=httpx.Request('POST','https://example.com'))
        with patch('httpx.AsyncClient.post', AsyncMock(return_value=response)), patch('backend.app.providers.betfair.utcnow', return_value=NOW):
            self.assertEqual((await catalogue('key','token'))['1.100']['selections'], META['1.100']['selections'])

    async def test_authenticated_protocol_publish_and_socket_cleanup(self):
        reader = asyncio.StreamReader()
        for message in [{'op':'connection'}, {'op':'status','id':1,'statusCode':'SUCCESS'},
                        {'op':'status','id':2,'statusCode':'SUCCESS'}, IMAGE]:
            reader.feed_data((json.dumps(message)+'\r\n').encode())
        reader.feed_eof()
        class Writer:
            messages = []
            closed = False
            def write(self, data): self.messages.append(json.loads(data))
            async def drain(self): pass
            def close(self): self.closed = True
            async def wait_closed(self): pass
        writer = Writer()
        published = []
        with patch('backend.app.providers.betfair.credentials', return_value=('key','token')), \
             patch('backend.app.providers.betfair.catalogue', AsyncMock(return_value=META)), \
             patch('backend.app.providers.betfair.utcnow', return_value=NOW), \
             patch('asyncio.open_connection', AsyncMock(return_value=(reader,writer))):
            with self.assertRaises(ConnectionError):
                await stream_once(published.append)
        self.assertTrue(writer.closed)
        self.assertEqual(len(published[0]),3)
        self.assertEqual([m['op'] for m in writer.messages], ['authentication','marketSubscription'])
        self.assertEqual(writer.messages[1]['marketDataFilter']['fields'], ['EX_BEST_OFFERS','EX_MARKET_DEF'])


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR/'test.db'
        db.initialize_database()

    def tearDown(self):
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def seed(self, book, prices=(2.,3.4,4.)):
        with db.database() as connection:
            for selection, price in zip(('Home','Uavgjort','Away'), prices):
                q = ReddiceQuote(id=selection,event_id=book,league='League',home_team='Home',away_team='Away',
                    kickoff=NOW+timedelta(hours=2),market='1X2',selection=selection,decimal_odds=price,observed_at=NOW)
                connection.execute(f'INSERT INTO {book}_quotes VALUES (?,?)',(q.id,q.model_dump_json()))

    def test_third_reference_never_a_target_expiry_and_deduplication(self):
        self.seed('reddice', (2.4,3.4,4.))
        self.seed('marathonbet')
        self.seed('betway')
        self.assertEqual(get_recommendations(NOW).recommendations, [])
        save(MarketCache(META).apply(IMAGE,NOW))
        feed = get_recommendations(NOW)
        pick = next(p for p in feed.recommendations if p.bookmaker_id=='reddice')
        self.assertEqual(pick.expires_at,(NOW+timedelta(seconds=30)).isoformat())
        self.assertFalse(any(p.bookmaker_id=='betfair' for p in feed.recommendations))
        self.assertTrue(next(b for b in feed.bookmakers if b['id']=='betfair')['reference_only'])
        self.assertEqual(get_recommendations(NOW+timedelta(seconds=30)).recommendations, [])
        with self.assertRaises(ValidationError):
            TargetQuote(bookmaker_id='betfair',fixture_id='x',home_team='Home',away_team='Away',kickoff=NOW+timedelta(hours=2),
                        market='h2h',outcome='home',decimal_odds=4,observed_at=NOW,source_reference='manual')
        _insert_rows([('ref','League',(NOW+timedelta(hours=2)).isoformat(),'Home','Away','Betfair Exchange UK',
                       2.,3.4,4.,2.5,1.9,1.9,NOW.isoformat())],source='live')
        with db.database() as connection:
            connection.execute('UPDATE odds SET captured_at=?',(NOW.isoformat(),))
            connection.execute('DELETE FROM marathonbet_quotes')
        self.assertEqual(get_recommendations(NOW).recommendations, [])

    def test_disconnect_clears_quotes_and_reports_safe_error(self):
        save(MarketCache(META).apply(IMAGE,NOW))
        invalidate('Disconnected')
        with db.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM betfair_quotes').fetchone()[0],0)
            self.assertEqual(connection.execute('SELECT error FROM betfair_sync').fetchone()[0],'Disconnected')

    def test_lifecycle_reconnect_and_cancellation(self):
        async def scenario():
            stream = BetfairStream()
            called = asyncio.Event()
            attempts = 0
            async def fail(publish):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise ValueError('secret-token')
                called.set()
                await asyncio.Event().wait()
            with patch('backend.app.betfair.stream_once', AsyncMock(side_effect=fail)), \
                 patch('backend.app.betfair.asyncio.sleep', AsyncMock()):
                stream.start()
                task = stream.task
                stream.start()
                self.assertIs(stream.task, task)
                await asyncio.wait_for(called.wait(),1)
                self.assertEqual(attempts, 2)
                with db.database() as connection:
                    self.assertNotIn('secret-token', connection.execute('SELECT error FROM betfair_sync').fetchone()[0])
                await stream.stop()
                self.assertTrue(task.done())
                self.assertIsNone(stream.task)
        asyncio.run(scenario())
