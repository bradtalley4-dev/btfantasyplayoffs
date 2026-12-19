import unittest
from provider_identity import translate
from provider_diagnostic import compare,normalize_position
from scoring import BASE
class IdentityTests(unittest.TestCase):
 def setUp(self):
    self.ref={('g','p'):dict(team='LAR',position='DE',**dict.fromkeys(BASE,0))}
    self.row=dict(game_id='1',player_id='2',team='LA',position='LB',stats=dict.fromkeys(BASE,0))
 def test_mapping(self):
    a,u=translate([self.row],{'2':'p'},{'1':'g'},self.ref); self.assertFalse(u); self.assertEqual(a[0]['player_id'],'p')
    a[0]['stats']['def_tackles_for_loss']=1
    self.assertEqual(compare(self.ref,a)['differences'][0]['point_delta'],'6.00')
    self.assertEqual(compare(self.ref,a,{'p':'LB'})['differences'][0]['point_delta'],'4.00')
 def test_unmapped(self): self.assertEqual(len(translate([self.row],{}, {},self.ref)[1]),1)
 def test_collision(self):
    with self.assertRaises(ValueError): translate([],{'1':'p','2':'p'},{},self.ref)
 def test_positions(self):
    for raw,expected in [('FB','RB'),('DE','DL'),('ILB','LB'),('SAF','DB'),('K',None),('unknown',None)]: self.assertEqual(normalize_position(raw),expected)
 def test_wrong_team(self):
    self.row['team']='BUF'; self.assertFalse(translate([self.row],{'2':'p'},{'1':'g'},self.ref)[0])
