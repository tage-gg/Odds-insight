import unittest
from datetime import datetime, timezone

from backend.app.direct_markets import add_direct_fixtures
from backend.app.providers.reddice import ReddiceQuote
from backend.app.providers.reddice_mapping import map_quotes
from backend.app.team_names import ALIASES, team_key


class TeamNamesTests(unittest.TestCase):
    def test_translations_typography_and_club_variants(self):
        for left, right in [
            ('Norge', 'Norway'), ('Sør-Korea', 'Korea Republic'),
            ('De forente arabiske emirater', 'UAE'),
            ('Bayern München', 'Bayern Munich'), ('FC København', 'FC Copenhagen'),
            ('Man Utd', 'Manchester United FC'), ('PSG', 'Paris Saint-Germain'),
            ('FC Internazionale Milano', 'Inter Milan'),
            ('Bodø/Glimt', 'FK Bodo Glimt'), ('F.C. Barcelona', 'Barcelona'),
            ('Arsenal F.C.', 'Arsenal'),
        ]:
            with self.subTest(left=left, right=right):
                self.assertEqual(team_key(left), team_key(right))

    def test_classes_are_normalized_and_preserved(self):
        for left, right in [
            ('Norge (K)', 'Norway Women'), ('Norge J19', 'Norway Women U19'),
            ('Norge G19', 'Norway U-19'), ('Norge under-21', 'Norway U21'),
            ('U21 Norge', 'Norway (U21)'), ('Kvinner Norge', 'Norway Ladies'),
            ('Man Utd (W) U-21', 'Manchester United under 21 Women'),
            ('Brann II', 'SK Brann 2'), ('Chelsea Res', 'Chelsea Reserves'),
        ]:
            with self.subTest(left=left, right=right):
                self.assertEqual(team_key(left), team_key(right))
        for left, right in [
            ('Norge', 'Norway Women'), ('Norge U19', 'Norway U21'),
            ('Norge G19', 'Norge J19'), ('Brann', 'Brann II'),
            ('Barcelona B', 'Barcelona'), ('Barcelona B', 'Barcelona II'),
            ('Manchester City', 'Manchester United'), ('Inter Miami', 'Inter Milan'),
            ('Kongo', 'DR Kongo'), ('Unknown FC', 'Unknown'),
        ]:
            with self.subTest(left=left, right=right):
                self.assertNotEqual(team_key(left), team_key(right))

    def test_keys_are_stable(self):
        for alias in ALIASES:
            self.assertEqual(team_key(team_key(alias)), team_key(alias), alias)

    def test_direct_sources_and_reference_mapping_share_identity(self):
        kickoff = datetime(2026, 10, 1, 18, tzinfo=timezone.utc)
        quotes = [ReddiceQuote(
            id=str(i), event_id=str(i), league=league, home_team=home, away_team=away,
            kickoff=kickoff, market='1X2', selection=home, decimal_odds=2.4,
            observed_at=datetime(2026, 9, 29, tzinfo=timezone.utc),
        ) for i, (league, home, away) in enumerate([
            ('Landskamper kvinner', 'Norge J19', 'Tyskland J19'),
            ('International Women', 'Norway Women U19', 'Germany Women U19'),
        ])]
        rows = [{'payload': q.model_dump_json()} for q in quotes]
        fixtures = {}
        add_direct_fixtures(fixtures, rows, datetime.fromisoformat)
        self.assertEqual(len(fixtures), 1)
        for book in ['norsk_tipping', 'betway', 'reddice', 'marathonbet']:
            mapped = map_quotes(rows, fixtures, bookmaker_id=book)
            self.assertEqual(len(mapped), 2)
            self.assertEqual(mapped[0].fixture_id, mapped[1].fixture_id)
            self.assertEqual(mapped[0].outcome, 'home')


if __name__ == '__main__':
    unittest.main()
