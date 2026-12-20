import unittest
from hybrid_preview import preview
from provisional import player_preview
from scoring import BASE

class ProvisionalTests(unittest.TestCase):
 def test_approved_value(self):
    s=preview({'def_tackles_solo':4},{'def_tackles_solo':3}); s.update(revision=1,decisions={})
    self.assertEqual(player_preview(s,'DB')['points'],'10.0')
    s['decisions']={'def_tackles_solo':{'value':'3'}}
    p=player_preview(s,'DB'); self.assertEqual(p['points'],'7.5'); self.assertEqual(p['power_points'],'9.375'); self.assertFalse(p['complete']); self.assertFalse(p['official'])
 def test_complete(self):
    zero=dict.fromkeys(BASE,0); s=preview(zero,zero); s.update(revision=1,decisions={})
    self.assertTrue(player_preview(s,'LB')['complete'])
 def test_retained_pending(self):
    zero=dict.fromkeys(BASE,0); s=preview({}, {},zero); s.update(revision=2,decisions={})
    self.assertEqual(set(player_preview(s,'LB')['pending']),set(BASE))
