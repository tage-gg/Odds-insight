import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.app import database as db
from backend.app.providers.reddice import ReddiceQuote
from backend.app.providers.reddice_mapping import map_quotes
from backend.app.recommendations import get_recommendations
from backend.app.service import _insert_rows
from backend.app.target_quotes import TargetQuote, store_quotes


class SharedFeedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = db.DATA_DIR, db.DATABASE_PATH
        db.DATA_DIR = Path(self.temp.name); db.DATABASE_PATH = db.DATA_DIR / 'test.db'
        db.initialize_database()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.kickoff = self.now + timedelta(days=1)
        self.fixture = dict(fixture_id='reference', league='Test league', home_team='Norway', away_team='Denmark', kickoff=self.kickoff.isoformat())
        _insert_rows([('reference', 'Test league', self.kickoff.isoformat(), 'Norway', 'Denmark', name,
                      2., 3.4, 4., 2.5, 1.9, 1.9, self.now.isoformat()) for name in ['Ref A', 'Ref B', 'Ref C']], source='live')

    def tearDown(self):
        db.DATA_DIR, db.DATABASE_PATH = self.original
        self.temp.cleanup()

    def quote(self, **changes):
        data = dict(id='raw', event_id='reddice-event', league='UEFA Nations League • Europa', home_team='Norge', away_team='Danmark',
                    kickoff=self.kickoff, market='1X2', selection='Norge', decimal_odds=2.4, observed_at=self.now)
        return ReddiceQuote(**(data | changes))

    def save_raw(self, **changes):
        q = self.quote(**changes)
        with db.database() as connection:
            connection.execute('INSERT OR REPLACE INTO reddice_quotes VALUES (?, ?)', (q.id, q.model_dump_json()))
        return q

    def test_reddice_and_coolbet_appear_in_same_feed_with_same_math(self):
        self.save_raw()
        store_quotes([TargetQuote(bookmaker_id='coolbet', fixture_id='reference', home_team='Norway', away_team='Denmark', kickoff=self.kickoff,
            market='h2h', outcome='home', decimal_odds=2.4, observed_at=self.now, source_reference='test')], now=self.now)
        picks = get_recommendations(self.now).recommendations
        self.assertEqual({p.bookmaker_id for p in picks}, {'coolbet', 'reddice'})
        self.assertEqual(picks[0].edge, picks[1].edge)
        self.assertEqual(picks[0].suggested_stake_eur, picks[1].suggested_stake_eur)
        self.assertEqual({p.fixture_id for p in picks}, {'reference'})

    def test_wrong_ambiguous_and_reversed_fixtures_are_not_matched(self):
        row = {'payload': self.quote().model_dump_json()}
        for change in [dict(home_team='Norway U21'), dict(home_team='Denmark', away_team='Norway'), dict(kickoff=(self.kickoff + timedelta(minutes=1)).isoformat())]:
            self.assertEqual(map_quotes([row], {'reference': self.fixture | change}), [])
        self.assertEqual(map_quotes([row], {'a':self.fixture, 'b':self.fixture | {'fixture_id':'other'}}), [])

    def test_expired_and_negative_quotes_follow_existing_filters(self):
        self.save_raw(observed_at=self.now-timedelta(minutes=6))
        self.assertEqual(get_recommendations(self.now).recommendations, [])
        self.assertEqual(len(get_recommendations(self.now, include_expired=True).recommendations), 1)
        self.save_raw(decimal_odds=1.5)
        self.assertEqual(get_recommendations(self.now).recommendations, [])

    def test_totals_require_same_line_and_quotes_do_not_supply_references(self):
        self.save_raw(market='Totalt', selection='Over 2.5', decimal_odds=2.2)
        self.assertEqual(len(get_recommendations(self.now).recommendations), 1)
        self.save_raw(market='Totalt', selection='Over 3.5', decimal_odds=2.2)
        self.assertEqual(get_recommendations(self.now).recommendations, [])
        self.save_raw()
        with db.database() as connection:
            connection.execute("DELETE FROM odds WHERE bookmaker='Ref C'")
        self.assertEqual(get_recommendations(self.now).recommendations, [])
