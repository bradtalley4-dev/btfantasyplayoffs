import unittest
from scoring import BASE
from hybrid_preview import preview
from provisional_standings import standings

class StandingsTests(unittest.TestCase):
 def setUp(self):
    self.pool={'p':('BUF','QB')}; self.games={'g':('SB','BUF','PHI')}; self.expected=[('g','p')]
    z=dict.fromkeys(BASE,0); z['passing_tds']=2
    s=preview(z,z); s.update(revision=1,decisions={}); self.snap={('g','p'):s}
    self.entries=[dict(name='A',picks={'AFC-O':'p'},pred={'AFC':'BUF'}),dict(name='B',picks={'BUF-O':'p'},pred={'AFC':'BUF'})]
 def test_bonus(self):
    a,b=standings(self.entries,self.pool,self.games,self.expected,self.snap)
    self.assertEqual(float(a['total']),12.5); self.assertEqual(float(a['rounds']['SB']),10); self.assertEqual(float(b['total']),10); self.assertFalse(a['official'])
 def test_missing(self):
    a,b=standings(self.entries,self.pool,self.games,self.expected,{})
    self.assertEqual(a['pending'],[('g','p')]); self.assertEqual(a['ranks']['total'],b['ranks']['total'])
 def test_duplicate(self):
    with self.assertRaises(ValueError): standings(self.entries,self.pool,self.games,self.expected*2,self.snap)
 def test_roster_totals(self):
    a,b=standings(self.entries,self.pool,self.games,self.expected,self.snap)
    self.assertEqual(a['players'][0]['total'],a['total'])
    self.assertEqual(a['players'][0]['bonus'],a['bonus'])
    self.assertEqual(a['players'][0]['pending_count'],0)
    a,b=standings(self.entries,self.pool,self.games,self.expected,{})
    self.assertEqual(a['players'][0]['pending_count'],1)
