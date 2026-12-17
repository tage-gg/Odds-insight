import unittest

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
