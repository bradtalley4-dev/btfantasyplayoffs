import unittest
from live_sample import run
class TestSample(unittest.TestCase):
 def test_snapshot(self):
  class Fake:
   def game_stats(self,g):
    assert g=='123'
    return [{'stats':{'passing_yards':'12','def_sacks':'0'}}]
  r=run('123',Fake()); self.assertEqual(r['coverage']['passing_yards'],{'available':1,'nonzero':1}); self.assertEqual(r['coverage']['def_sacks']['nonzero'],0); self.assertFalse(r['official_database_changed']); self.assertFalse(r['provider_accuracy_verified'])
 def test_invalid(self):
  for g in (None,123,'abc','１２３','1'*16):
   with self.assertRaises(ValueError): run(g)
 def test_discovery(self):
  from live_sample import discover
  class Fake:
   def page(self,p,endpoint):
    assert endpoint=='games'
    row=dict(id=123,season=2025,week=15,postseason=False,visitor_team={'abbreviation':'BUF'},home_team={'abbreviation':'NE'},status='Final',home_team_score=0,visitor_team_score=17)
    return {'data':[row,dict(row,id=124,week=14)],'meta':{}}
  game=discover(2025,15,Fake())['games'][0]
  self.assertEqual((game['home_score'],game['away_score']),(0,17))
  self.assertEqual(discover(2025,15,Fake())['games'][0]['id'],'123')
  self.assertEqual(len(discover(2025,15,Fake())['games']),1)
  with self.assertRaises(ValueError): discover(2025,19,Fake())
