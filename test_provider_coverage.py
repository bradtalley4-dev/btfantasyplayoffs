import unittest
from provider_diagnostic import compare
from scoring import BASE
from bdl_adapter import normalize
class Coverage(unittest.TestCase):
 def test_unknown_position_and_partial_delta(self):
    r={('g','p'):dict(team='BUF',position='DE',**dict.fromkeys(BASE,0))}
    s=dict(game_id='g',player_id='p',team='BUF',position=None,stats={'def_tackles_solo':1})
    d=compare(r,[s]); self.assertEqual(d['counts']['provider_position_unknown'],1); self.assertNotIn('position_disagreement',d['counts']); self.assertIsNone(d['differences'][0]['point_delta']); self.assertEqual(float(d['differences'][0]['comparable_point_delta']),2)
 def test_raw_states(self):
    r=normalize(dict(player={'id':1},game={'id':2},team={'abbreviation':'BUF'},solo_tackles=None,total_tackles=0))
    self.assertEqual(r['raw_field_states'],{'solo_tackles':'null','total_tackles':'present'}); self.assertIsNone(r['stats']['def_tackles_solo'])
 def test_full_positions(self):
    from provider_diagnostic import normalize_position
    for raw,expected in [('Linebacker','LB'),('Defensive End','DL'),('Place kicker','K'),('Wide Receiver','WR'),('Safety','DB'),('Punter','P')]:
        self.assertEqual(normalize_position(raw),expected)
 def test_candidate_not_scored(self):
    r=normalize(dict(player={'id':1},game={'id':2},team={'abbreviation':'BUF'},fumbles_recovered=1,interception_touchdowns=1,kick_return_touchdowns=None))
    self.assertEqual(r['candidate_components']['fumbles_recovered'],'1'); self.assertEqual(r['stats']['fumble_recovery_opp'],'1'); self.assertIsNone(r['stats']['def_tds']); self.assertIsNone(r['candidate_components']['kick_return_touchdowns'])
