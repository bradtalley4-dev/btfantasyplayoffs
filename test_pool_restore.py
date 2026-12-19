import unittest
from pool_draft import DraftApproval
class RestoreTest(unittest.TestCase):
 def test_restore(self):
  a=DraftApproval(); players=[dict(id=p,name=p,team='BUF',pos='QB',status=s,reference_ppg=5) for p,s in [('active','ACT'),('dev','DEV'),('ret','RET'),('inactive','INA')]]
  d=a.preview(dict(season='2025',teams=['BUF'],players=players,warnings=[])); self.assertEqual({p['id'] for p in d['players']},{'active','inactive'})
  with self.assertRaises(ValueError): a.restore(d['draft_token'],['ret'])
  r=a.restore(d['draft_token'],['dev']); self.assertEqual(len(r['players']),3); self.assertEqual(next(p for p in r['players'] if p['id']=='dev')['reference_ppg'],5)
  with self.assertRaises(ValueError): a.restore(d['draft_token'],['dev'])
 def test_manual_roundtrip(self):
  teams='BUF BAL CIN CLE DEN HOU KC PHI DAL NYG SEA SF LAR DET'.split()
  players=[dict(id=t+p,name=t+p,team=t,pos=p,status='ACT',reference_ppg=7) for t in teams for p in ['QB','RB','WR','TE','DL','LB']]
  a=DraftApproval(); d=a.preview(dict(season='2025',teams=teams,players=players,warnings=[]))
  e=a.exclude(d['draft_token'],['BUFRB','KCLB']); self.assertEqual(len(e['players']),82)
  with self.assertRaises(ValueError): a.restore(d['draft_token'],['BUFRB'])
  with self.assertRaises(ValueError): a.restore(e['draft_token'],['missing'])
  r=a.restore(e['draft_token'],['BUFRB','KCLB']); self.assertEqual(r['players'],sorted(players,key=lambda p:(p['team'],p['pos'],p['name'],p['id'])))
  self.assertEqual(r['warnings'],[]); self.assertEqual(r['excluded_players'],[])
