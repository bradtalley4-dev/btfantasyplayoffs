import unittest
from provider_monitor import observe
class MonitorTest(unittest.TestCase):
    def test_changes_and_failure(self):
        class Fake:
            def __init__(self): self.i=0
            def game_stats(self,game):
                self.i+=1
                if self.i==2: raise RuntimeError('secret')
                return [{'player_id':'1','stats':{'yards':10 if self.i==1 else 8,'td':0 if self.i==1 else None}}]
        rows=list(observe(Fake(),'1',3,sleep=lambda _:None))
        self.assertTrue(rows[0]['baseline']); self.assertFalse(rows[1]['ok']); self.assertNotIn('secret',str(rows)); self.assertEqual(rows[2]['changed_fields'],2); self.assertEqual(rows[2]['became_unavailable'],1)
    def test_bounds(self):
        with self.assertRaises(ValueError): list(observe(None,'1',2,1))
