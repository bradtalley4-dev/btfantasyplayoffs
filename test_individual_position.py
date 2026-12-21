import unittest
from unittest.mock import Mock,patch
from recovered_identity import approve_position,review_candidates
from pool_draft import DraftApproval
class IndividualPositionTest(unittest.TestCase):
 def setUp(self):
  self.d=DraftApproval(); t=self.d.preview({'players':[]})['draft_token']; self.row=dict(provider_id='1',reference_id='a',position='DL',provider_position='LB',requires_individual_review=True); self.r=dict(draft_token=t,suggestions=[],position_review=[self.row]); self.j=Mock(); self.j.status.return_value=dict(state='complete',result=self.r)
 @patch('recovered_identity.approve_bulk')
 def test_approve(self,b):
  approve_position(self.j,self.d,'db','job',True,'1','a'); b.assert_called_once_with('db',[self.row],True)
 @patch('recovered_identity.approve_bulk')
 def test_reject(self,b):
  for confirmed,p,r in [(False,'1','a'),(True,'2','a')]:
   with self.assertRaises(ValueError): approve_position(self.j,self.d,'db','job',confirmed,p,r)
  self.r['season_game_report']={'position_review':[{**self.row,'reference_id':'b'}]}; self.assertFalse(review_candidates(self.r)); b.assert_not_called()
