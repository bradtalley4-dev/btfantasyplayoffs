import unittest
from live_game_status import snapshot

class StatusTests(unittest.TestCase):
    def test_conservative(self):
        game={'status':'scheduled'}
        row={'status':'In Progress','home_score':7,'visitor_score':0}
        self.assertEqual(snapshot(row,game)['status'],'live')
        self.assertIsNone(snapshot(dict(row,status='unknown'),game))
        self.assertIsNone(snapshot(dict(row,home_score=None),game))
    def test_final_not_official(self):
        row={'status':'Final','home_score':7,'visitor_score':0}
        self.assertEqual(snapshot(row,{'status':'live'})['status'],'reported')
        self.assertIsNone(snapshot(row,{'status':'final'}))
        self.assertIsNone(snapshot(dict(row,home_score=0),{'status':'live'}))
        self.assertIsNone(snapshot(dict(row,status='live'),{'status':'reported'}))

    def test_nfl_game_fields(self):
        game = {'status': 'scheduled'}
        row = dict(home_team_score=0, visitor_team_score=7, visitor_score=99)
        for status in ('0:23 - 2nd', '15:00 - 3rd', '11:58 - 4th'):
            self.assertEqual(snapshot(dict(row, status=status), game),
                             dict(status='live', home_score=0, away_score=7))
        final = dict(row, status='Final')
        self.assertEqual(snapshot(final, game)['status'], 'reported')
        self.assertIsNone(snapshot(dict(final, visitor_team_score=None), game))
        self.assertIsNone(snapshot(dict(row, status='99:99 - 4th'), game))
