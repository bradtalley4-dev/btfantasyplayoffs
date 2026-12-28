from datetime import date
from unittest.mock import patch
import unittest
import server
from pool_draft import nfl_season, playoff_field, review_pool


class PoolReadiness(unittest.TestCase):
    def test_rollover(self):
        for month in (1, 2, 3, 12):
            self.assertEqual(nfl_season(date(2027, month, 1)), 2026 if month <= 2 else 2027)

    @patch.dict('os.environ', BT_MODE='production')
    @patch('server.nfl_season', return_value=2026)
    def test_production_review(self, season):
        for year, review in [('2025','2025'), ('2027','2027'), ('2026',None), ('2026','2025')]:
            with self.assertRaises(ValueError):
                server.check_publication(year, {'reviewed_season': review})
        server.check_publication('2026', {'reviewed_season':'2026'})
        with patch.dict('os.environ', BT_MODE='staging'):
            server.check_publication('2025', {})

    def test_byes_with_unknown_opponents(self):
        teams='BUF BAL CIN CLE DEN HOU PHI DAL NYG SEA SF LAR'.split()
        games=[dict(season='2026', game_type='WC', away_team=a, home_team=b)
               for a,b in zip(teams[::2], teams[1::2])]
        with patch('pool_draft.rows', return_value=games):
            with self.assertRaisesRegex(ValueError,'Bye teams'):
                playoff_field(2026,None)
            games.extend(dict(season='2026',game_type='DIV',away_team='TBD',home_team=t)
                         for t in ('KC','DET'))
            self.assertEqual(playoff_field(2026,None)['bye_teams'], {'AFC':'KC','NFC':'DET'})
            with self.assertRaises(ValueError):
                playoff_field(2026,None,['PIT','DET'])

    def test_missing_and_ambiguous(self):
        report=review_pool(dict(teams=['BUF'], players=[dict(team='BUF', pos='QB')],
                                warnings=[dict(reason='Missing identity or ambiguous position')]))
        self.assertEqual(report['missing'], ['BUF defense'])
        self.assertEqual(report['unresolved'], 1)
        self.assertTrue(report['issue'])
