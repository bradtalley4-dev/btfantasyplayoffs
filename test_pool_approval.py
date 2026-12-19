import unittest,time
from pool_draft import DraftApproval
from lifecycle import LifecycleStore
class ApprovalTest(unittest.TestCase):
 def test_publish(self):
  s=LifecycleStore(':memory:'); a=DraftApproval()
  teams='BUF BAL CIN CLE DEN HOU KC PHI DAL NYG SEA SF LAR DET'.split()
  d=dict(season='2025',teams=teams,players=[dict(id=t+p,name=t+p,team=t,pos=p) for t in teams for p in ['QB','RB','WR','TE','DL','LB']])
  token=a.preview(d)['draft_token']; deadline=time.time()+3600
  with self.assertRaises(ValueError): a.publish(s,token,deadline,False)
  with self.assertRaises(ValueError): a.publish(s,'wrong',deadline,True)
  self.assertEqual(s.catalog(),[])
  self.assertTrue(a.publish(s,token,deadline,True)['published']); self.assertEqual(len(s.pool('2025')),84)
  with self.assertRaises(ValueError): a.publish(s,token,deadline,True)
  with self.assertRaises(ValueError): a.publish(s,a.preview(d)['draft_token'],deadline,True)
  s.db.close()
