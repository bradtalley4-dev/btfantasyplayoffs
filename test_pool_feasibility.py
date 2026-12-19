import unittest
from pool_draft import validate_feasibility
class FeasibilityTest(unittest.TestCase):
 def test_constraints(self):
  teams='BUF BAL CIN CLE DEN HOU KC PHI DAL NYG SEA SF LAR DET'.split()
  players=[dict(id=t+p,team=t,pos=p) for t in teams for p in ['QB','RB','WR','TE','DL','LB']]
  validate_feasibility(dict(teams=teams,players=players))
  for subset in ([p for p in players if p['pos']!='TE'],[p for p in players if p['pos']!='LB']):
   with self.assertRaises(ValueError): validate_feasibility(dict(teams=teams,players=subset))
