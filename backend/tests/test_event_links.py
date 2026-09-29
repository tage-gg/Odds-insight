import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.app.event_links import event_link, marathon_event_url
from backend.app.providers.reddice import ReddiceQuote
from backend.app.providers.reddice_mapping import map_quotes
from backend.app.providers.marathonbet import normalize_api

NOW = datetime(2026, 9, 29, 10, tzinfo=timezone.utc)


class EventLinksTests(unittest.TestCase):
    def quote(self, event_id, **changes):
        return ReddiceQuote(id='quote', event_id=event_id, league='League', home_team='Home', away_team='Away',
                            kickoff=NOW+timedelta(hours=2), market='1X2', selection='Home',
                            decimal_odds=2.4, observed_at=NOW, **changes)

    def test_saved_ids_map_to_verified_routes(self):
        for book, identity, expected in [
            ('betway', 'betway:17265258', 'https://betway.com/g/en/sports/event/17265258'),
            ('norsk_tipping', 'nt:8688789.1', 'https://www.norsk-tipping.no/sport/oddsen?event=8688789.1'),
            ('betinasia', 'black:2026-09-29,Home,Away', 'https://black.betinasia.com/sportsbook#event-feed=2026-09-29%2CHome%2CAway'),
        ]:
            with self.subTest(book=book):
                q=self.quote(identity)
                self.assertEqual(event_link(book,q),expected)
                fixtures={'f':dict(fixture_id='f',home_team='Home',away_team='Away',kickoff=q.kickoff.isoformat())}
                mapped=map_quotes([{'payload':q.model_dump_json()}],fixtures,bookmaker_id=book)
                self.assertEqual(mapped[0].event_url,expected)

    def test_untrusted_links_do_not_drop_valid_odds(self):
        q=self.quote('api:123',event_url='https://reddice.com.evil.example/event/123')
        self.assertIsNone(event_link('reddice',q))
        fixtures={'f':dict(fixture_id='f',home_team='Home',away_team='Away',kickoff=q.kickoff.isoformat())}
        mapped=map_quotes([{'payload':q.model_dump_json()}],fixtures)
        self.assertEqual(len(mapped),1)
        self.assertIsNone(mapped[0].event_url)
        for identity in ('betway:12/../34','betway:12?outcome=evil','betway:0'):
            self.assertIsNone(event_link('betway',self.quote(identity)))

    def test_explicit_provider_links_and_legacy_polymarket_survive(self):
        for book,url in [('coolbet','https://www.coolbet.com/example-event'),
                         ('reddice','https://www.reddice.com/example-event')]:
            self.assertEqual(event_link(book,self.quote('id',event_url=url)),url)
        url='https://polymarket.com/event/example-match'
        self.assertEqual(event_link('polymarket',self.quote('id',source_url=url)),url)
        self.assertIsNone(event_link('polymarket',self.quote('id',source_url='https://polymarket.com/sports/soccer/games')))

    def test_marathon_uses_provider_slugs_not_guessed_team_names(self):
        data=json.loads((Path(__file__).parent/'fixtures/marathonbet_tournament.json').read_text())
        event=data['prematchEvents'][0]
        expected='https://new.marathonbet.com/en/betting/event/football/uefa-nations-league/czech-republic-vs-england'
        self.assertEqual(marathon_event_url(event),expected)
        quotes,_=normalize_api({'items':[{'sportCode':'Football','events':[event]}]},NOW)
        self.assertEqual(len(quotes),3)
        self.assertTrue(all(q.event_url==expected for q in quotes))
        event['seo']['matchSlug']='../other-event'
        self.assertIsNone(marathon_event_url(event))
