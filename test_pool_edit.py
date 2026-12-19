import unittest,time
from pool_draft import DraftApproval
from lifecycle import LifecycleStore
class EditTest(unittest.TestCase):
 def test_exclude(self):
  teams='BUF BAL CIN CLE DEN HOU KC PHI DAL NYG SEA SF LAR DET'.split()
  players=[dict(id=t+p,name=t+p,team=t,pos=p) for t in teams for p in ['QB','RB','WR','TE','DL','LB']]
  a=DraftApproval(); s=LifecycleStore(':memory:'); token=a.preview(dict(season='2025',teams=teams,players=players))['draft_token']
  for ids in [['missing'],['BUFDL','BUFLB']]:
   with self.assertRaises(ValueError): a.exclude(token,ids)
  d=a.exclude(token,['BUFRB']); self.assertEqual(len(d['players']),83); self.assertEqual(s.catalog(),[])
  with self.assertRaises(ValueError): a.publish(s,token,time.time()+3600,True)
  a.publish(s,d['draft_token'],time.time()+3600,True); self.assertNotIn('BUFRB',[p['id'] for p in s.pool('2025')]); s.db.close()
