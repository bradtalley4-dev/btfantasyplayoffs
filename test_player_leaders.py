import unittest
from provisional_dashboard import player_leaders
from scoring import BASE,RULES
class PlayerLeadersTest(unittest.TestCase):
 def test_base_scores_and_pending(self):
    def snap(y,pending):
        return dict(values={**dict.fromkeys(BASE,0),'rushing_yards':y},sources=dict.fromkeys(BASE,'live'),pending=pending,disputes={},decisions={},revision=1)
    rows=player_leaders({'a':('BUF','RB'),'b':('KC','RB')},{('g','a'):snap(100,[]),('h','a'):snap(50,[]),('g','b'):snap(200,['carries'])},RULES)
    self.assertEqual([r['id'] for r in rows],['b','a']); self.assertEqual(float(rows[0]['score']),20); self.assertEqual(rows[0]['pending_count'],1); self.assertEqual(float(rows[1]['score']),15); self.assertEqual(rows[1]['records'],2)
