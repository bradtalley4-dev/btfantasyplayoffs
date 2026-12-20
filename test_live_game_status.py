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
