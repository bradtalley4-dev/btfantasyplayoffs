import unittest
from provider_diagnostic import compare,reference
from scoring import BASE
class DiagnosticTests(unittest.TestCase):
 def setUp(self):
    self.r={('g','p'):dict(team='BUF',**dict.fromkeys(BASE,0))}; self.s=dict(game_id='g',player_id='p',team='BUF',position='DL',stats=dict.fromkeys(BASE,0))
 def test_equal(self): self.assertEqual(compare(self.r,[self.s])['differences'],[])
 def test_delta(self):
    self.s['stats']['def_tackles_for_loss']=1; self.assertEqual(compare(self.r,[self.s])['differences'][0]['point_delta'],'6.00')
 def test_missing(self):
    self.s['stats']['def_sacks']=None; self.assertIsNone(compare(self.r,[self.s])['differences'][0]['point_delta'])
 def test_duplicate(self):
    with self.assertRaises(ValueError): compare(self.r,[self.s,self.s])
 def test_team(self):
    self.s['team']='KC'; self.assertEqual(len(compare(self.r,[self.s])['unmatched']),1)
 def test_nonfinite(self):
    self.s['stats']['def_sacks']='NaN'
    with self.assertRaises(ValueError): compare(self.r,[self.s])
 def test_reference_only(self): self.assertEqual(compare(self.r,[])['reference_only'],[('g','p')])
if __name__=='__main__': unittest.main()
