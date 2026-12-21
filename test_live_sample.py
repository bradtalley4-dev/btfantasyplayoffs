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
