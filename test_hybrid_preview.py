import unittest
from hybrid_preview import preview
from provider_workflow import suggestions
class HybridTest(unittest.TestCase):
 def test_null_and_retention(self):
    r=preview({'passing_yards':None},previous={'passing_yards':20})
    self.assertEqual(r['values']['passing_yards'],'20'); self.assertIsNone(r['values']['def_tds']); self.assertFalse(r['official'])
 def test_supplement_and_dispute(self):
    r=preview({'def_tds':2,'fumble_recovery_opp':3,'def_tackles_solo':4},{'def_tds':1,'fumble_recovery_opp':0,'def_tackles_solo':3})
    self.assertEqual(r['values']['def_tds'],'1'); self.assertEqual(r['values']['fumble_recovery_opp'],'0'); self.assertEqual(r['disputes']['def_tackles_solo']['supplement'],'3')
 def test_suffix_collision(self):
    rows=[dict(player_id='1',player_name='John Smith Jr.',team='BUF')]; ref={('g','p'):dict(player_display_name='John Smith',team='BUF')}
    self.assertEqual(len(suggestions(rows,ref,{})),1)
    rows.append(dict(player_id='2',player_name='John Smith III',team='BUF'))
    self.assertEqual(suggestions(rows,ref,{}),[])
