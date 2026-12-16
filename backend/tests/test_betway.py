import asyncio
import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from backend.app import database as db
from backend.tests.legacy_main import app
from backend.app.providers.betway import normalize_api, extract_snapshot, fetch_quotes, request_payload, normalize_league, extract_league, extract_leagues, ALL_URL, GROUP_PREFIX
from backend.app.recommendations import get_recommendations
from backend.app.service import _insert_rows
from backend.app.bookmakers import reference_family, is_funded_bookmaker, safe_link

NOW = datetime(2026, 9, 28, 10, tzinfo=timezone.utc)
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/betway_highlights.json').read_text())


class ParserTests(unittest.TestCase):
    def test_recorded_response(self):
        quotes, skipped = normalize_api(FIXTURE, NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual([q.selection for q in quotes], ['Turkey', 'Uavgjort', 'Italy'])
        self.assertEqual(quotes[0].decimal_odds, 2.625)
        self.assertEqual(quotes[0].kickoff.isoformat(), '2026-09-28T18:45:00+00:00')
        self.assertEqual(reference_family('Betway UK'), 'betway')
        self.assertTrue(is_funded_bookmaker('Betway'))
        self.assertIsNone(safe_link('betway', 'https://betway.com.evil.test/'))

    def test_ineligible_events_and_markets(self):
        for table, field, value in [
            ('events', 'IsLive', True), ('events', 'IsVirtual', True),
            ('events', 'IsOutright', True), ('events', 'IsSuspended', True),
            ('events', 'CategoryCName', 'tennis'), ('events', 'Milliseconds', 1),
            ('markets', 'TypeCName', 'first-half-win-draw-win'),
            ('markets', 'IsSuspended', True), ('markets', 'EventId', 1),
            ('outcomes', 'IsActive', False), ('outcomes', 'IsDisplay', False),
            ('outcomes', 'OddsDecimal', True), ('outcomes', 'OddsDecimal', float('nan')),
            ('outcomes', 'OddsDecimal', 1), ('outcomes', 'MarketId', 1),
            ('outcomes', 'BetName', 'Wrong team')]:
            with self.subTest(table=table, field=field):
                data = copy.deepcopy(FIXTURE)
                next(iter(data[table].values()))[field] = value
                self.assertEqual(normalize_api(data, NOW), ([], 1))
        data = copy.deepcopy(FIXTURE)
        data['outcomes'].pop(next(iter(data['outcomes'])))
        self.assertEqual(normalize_api(data, NOW), ([], 1))

    def test_flight_extraction_split_chunks_duplicate_and_unknown_format(self):
        record = '2e:' + json.dumps(['$', '$L57', None, {'initialData': {'emos': FIXTURE}}]) + '\n'
        def html(chunks):
            return ''.join('<script>self.__next_f.push(' + json.dumps([1, c]) + ')</script>' for c in chunks)
        self.assertEqual(extract_snapshot(html([record[:50], record[50:]])), FIXTURE)
        self.assertEqual(extract_snapshot(html([record, record])), FIXTURE)
        changed = copy.deepcopy(FIXTURE)
        next(iter(changed['outcomes'].values()))['OddsDecimal'] = 9
        with self.assertRaises(ValueError):
            extract_snapshot(html([record, '30:' + json.dumps({'emos': changed})]))
        with self.assertRaises(ValueError):
            extract_snapshot('<html>Access denied</html>')


class FetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_leagues_fetched_and_duplicate_matches_collapsed(self):
        urls = [GROUP_PREFIX + 'england/premier-league', GROUP_PREFIX + 'international/friendlies']
        async def request(url=ALL_URL):
            return urls if url == ALL_URL else LEAGUE
        with patch('backend.app.providers.betway.request_payload', AsyncMock(side_effect=request)) as transport, patch(
                'backend.app.providers.betway.normalize_league', side_effect=lambda p: normalize_league(p, NOW)):
            quotes, _ = await fetch_quotes()
            self.assertEqual(len(quotes), 3)
            self.assertEqual(transport.await_count, 3)
            for url in urls:
                transport.assert_any_await(url)

    async def test_parallel_fetch_is_bounded_and_fetches_every_league(self):
        urls = [GROUP_PREFIX + f'test/league-{i}' for i in range(11)]
        active = peak = 0
        visited = []

        async def request(url=ALL_URL):
            nonlocal active, peak
            if url == ALL_URL:
                return urls
            active += 1
            peak = max(peak, active)
            try:
                await asyncio.sleep(0)
                visited.append(url)
                return LEAGUE
            finally:
                active -= 1

        with patch('backend.app.providers.betway.MAX_PARALLEL_REQUESTS', 3), patch(
                'backend.app.providers.betway.request_payload', side_effect=request), patch(
                'backend.app.providers.betway.normalize_league', side_effect=lambda p: normalize_league(p, NOW)):
            quotes, _ = await fetch_quotes()
        self.assertEqual(peak, 3)
        self.assertCountEqual(visited, urls)
        self.assertEqual(len(quotes), 3)
        self.assertEqual(active, 0)

    async def test_one_failed_league_rejects_partial_snapshot(self):
        with patch('backend.app.providers.betway.request_payload', AsyncMock(side_effect=[
                [GROUP_PREFIX + 'england/premier-league'], RuntimeError('Fetch failed')])):
            with self.assertRaises(RuntimeError):
                await fetch_quotes()

    async def test_transport_failure_and_invalid_html(self):
        for status, body in [(22, b''), (28, b''), (0, b'<html>blocked</html>')]:
            process = AsyncMock()
            process.returncode = status
            process.communicate.return_value = (body, b'')
            with patch('asyncio.create_subprocess_exec', return_value=process):
                with self.assertRaises(RuntimeError):
                    await request_payload()

    async def test_http_failure_reports_status_and_affected_page(self):
        for url, page in [(ALL_URL, 'All-siden'), (GROUP_PREFIX + 'england/premier-league', 'en ligaside')]:
            process = AsyncMock()
            process.returncode = 22
            process.communicate.return_value = (b'', b'ODDS_HTTP_STATUS:404\n')
            with patch('asyncio.create_subprocess_exec', return_value=process):
                with self.assertRaisesRegex(RuntimeError, f'HTTP 404 for {page}'):
                    await request_payload(url)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name)
        db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.client = TestClient(app)
        self.clock = patch('backend.app.betway.utcnow', return_value=NOW)
        self.clock.start()
        self.quotes, _ = normalize_api(FIXTURE, NOW)

    def tearDown(self):
        self.clock.stop()
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def refresh(self, quotes):
        with patch('backend.app.betway.fetch_quotes', new=AsyncMock(return_value=(quotes, 0))):
            return self.client.post('/api/betway/refresh')

    def test_refresh_failure_preserves_prices_and_rate_limits(self):
        self.assertEqual(self.refresh(self.quotes).status_code, 200)
        self.assertEqual(self.refresh(self.quotes).status_code, 429)
        with db.database() as c:
            c.execute('UPDATE betway_sync SET last_attempt=NULL')
        with patch('backend.app.betway.fetch_quotes', new=AsyncMock(side_effect=RuntimeError('HTTP failed'))):
            self.assertEqual(self.client.post('/api/betway/refresh').status_code, 502)
        feed = self.client.get('/api/betway/odds').json()
        self.assertEqual(len(feed['quotes']), 3)
        self.assertEqual(feed['status']['error'], 'HTTP failed')
        self.assertEqual(feed['quotes'][0]['observed_at'], self.quotes[0].model_dump(mode='json')['observed_at'])

    def test_success_replaces_snapshot_and_shared_analysis_uses_betway(self):
        self.assertEqual(self.refresh(self.quotes).status_code, 200)
        q = self.quotes[0].model_copy(update={'decimal_odds': 2.4})
        with db.database() as c:
            c.execute('UPDATE betway_sync SET last_attempt=NULL')
        self.assertEqual(self.refresh([q]).status_code, 200)
        self.assertEqual(len(self.client.get('/api/betway/odds').json()['quotes']), 1)
        _insert_rows([('ref', q.league, q.kickoff.isoformat(), q.home_team, q.away_team, name,
                      2., 3.4, 4., 2.5, 1.9, 1.9, NOW.isoformat()) for name in ['Ref A', 'Ref B', 'Ref C']], source='live')
        with db.database() as c:
            c.execute('UPDATE odds SET captured_at=?', (NOW.isoformat(),))
        feed = get_recommendations(NOW)
        self.assertEqual(len(feed.recommendations), 1)
        self.assertEqual(feed.recommendations[0].bookmaker_id, 'betway')
        self.assertEqual(feed.recommendations[0].quote_source, 'betway:public-overview')
        self.assertEqual(get_recommendations(NOW + timedelta(minutes=6)).recommendations, [])
        with db.database() as c:
            c.execute("DELETE FROM odds WHERE bookmaker='Ref C'")
        self.assertEqual(get_recommendations(NOW).recommendations, [])


LEAGUE = json.loads((Path(__file__).parent / 'fixtures/betway_league.json').read_text())


class LeagueTests(unittest.TestCase):
    def flight(self, value):
        record = '13:' + json.dumps(value) + '\n'
        return ''.join('<script>self.__next_f.push(' + json.dumps([1, c]) + ')</script>'
                       for c in (record[:100], record[100:]))

    def test_all_discovery_and_league_extraction(self):
        page = self.flight({'allTabData': {'sections': [{'id': 'england', 'items': [
            {'id': 'premier-league'}, {'id': 'championship'}, {'id': 'premier-league'}]}]}})
        self.assertEqual(extract_leagues(page), [GROUP_PREFIX + 'england/championship', GROUP_PREFIX + 'england/premier-league'])
        with self.assertRaises(ValueError):
            extract_leagues(self.flight({'allTabData': {'sections': [{'id': '..', 'items': [{'id': 'evil'}]}]}}))
        self.assertEqual(extract_league(self.flight({'matchEmos': [LEAGUE], 'outrightEmos': [{'bad': 'data'}]})), LEAGUE)
        with self.assertRaises(ValueError):
            extract_league(self.flight({'upcomingEmos': [LEAGUE]}))

    def test_standard_market_only_and_selection_mapping(self):
        quotes, skipped = normalize_league(LEAGUE, NOW)
        self.assertEqual((len(quotes), skipped), (3, 0))
        self.assertEqual([(q.selection, q.decimal_odds) for q in quotes],
                         [('Turkey', 2.625), ('Uavgjort', 3.5), ('Italy', 2.5)])
        # Recorded league data also contains 1Up/2Up/protection markets; none count.
        data = copy.deepcopy(LEAGUE)
        data['markets'].pop('641050819')
        self.assertEqual(normalize_league(data, NOW), ([], 1))

    def test_invalid_live_suspended_mismatched_and_incomplete_markets(self):
        for table, identity, field, value in [
            ('events', '17265258', 'started', True),
            ('events', '17265258', 'outright', True),
            ('events', '17265258', 'startsAt', '2020-01-01T00:00:00Z'),
            ('scoreboards', '17265258', 'eventId', 1),
            ('scoreboards', '17265258', 'started', True),
            ('markets', '641050819', 'suspended', True),
            ('markets', '641050819', 'outcomes', [2645886489]),
            ('outcomes', '2645886489', 'oddsDecimal', float('nan')),
            ('outcomes', '2645886489', 'oddsDecimal', True),
            ('outcomes', '2645886489', 'participantId', 'wrong'),
            ('outcomes', '2645886489', 'suspended', True),
            ('outcomes', '2645886489', 'displayed', False)]:
            with self.subTest(table=table, field=field):
                data = copy.deepcopy(LEAGUE)
                data[table][identity][field] = value
                self.assertEqual(normalize_league(data, NOW), ([], 1))

    def test_conflicting_chunks_fail(self):
        changed = copy.deepcopy(LEAGUE)
        changed['outcomes']['2645886489']['oddsDecimal'] = 9
        with self.assertRaises(ValueError):
            extract_league(self.flight({'matchEmos': [LEAGUE, changed]}))


class ActiveBetwayTests(unittest.IsolatedAsyncioTestCase):
    def test_enabled_and_bounded_rotation(self):
        import os
        from backend.app.monitor import sources
        from backend.app.providers import betway
        with patch.dict(os.environ,clear=True):
            self.assertIs(sources()['betway'][1],betway)
            os.environ['BETWAY_ENABLED']='false'
            self.assertNotIn('betway',sources())
        fixed=[GROUP_PREFIX+s for s in betway.CORE]
        leagues=fixed+[GROUP_PREFIX+'other/'+str(i) for i in range(128)]
        batches=[betway.round_urls(leagues,i) for i in range(32)]
        self.assertTrue(all(len(batch)==12 and set(fixed)<=set(batch) for batch in batches))
        self.assertEqual(set().union(*batches),set(leagues))

    def test_stale_http_data_rejected(self):
        from backend.app.providers.betway import response_time, UnavailableLeague
        from email.utils import format_datetime
        def headers(age, seconds=0):
            return f'ODDS_DATE:{format_datetime(NOW-timedelta(seconds=seconds))}\nODDS_AGE:{age}\n'.encode()
        self.assertEqual(response_time(headers('',3),NOW),NOW-timedelta(seconds=3))
        self.assertEqual(response_time(headers('8',3),NOW),NOW-timedelta(seconds=8))
        for invalid in (b'',headers('',60),headers('60'),headers('-1')):
            with self.assertRaises(UnavailableLeague):
                response_time(invalid,NOW)

    async def test_price_review_only_fetches_original_league(self):
        url=GROUP_PREFIX+'england/premier-league'
        with patch('backend.app.providers.betway.request_payload',side_effect=[[url],dict(LEAGUE,observed_at=NOW),dict(LEAGUE,observed_at=NOW)]) as request:
            quotes,_=await fetch_quotes()
            request.reset_mock()
            checked,_=await fetch_quotes(quote_id=quotes[0].id)
            self.assertEqual(checked,quotes)
            request.assert_awaited_once_with(url)
