import unittest
from unittest.mock import Mock,patch
from recovered_identity import approve_manual
from season_identity import supplement
from pool_draft import DraftApproval
class ManualIdentityTest(unittest.TestCase):
    def test_observation_and_approval(self):
        pool=[dict(id='00-1',name='Different Name',team='BUF',pos='DL')]
        row=dict(player_id='123',player_name='Alternate Name',team='BUF',position='LB')
        extra=supplement(pool,{'suggestions':[]},[row])
        self.assertEqual(len(extra['manual_observations']),1)
        self.assertEqual(supplement(pool,{'suggestions':[]},[row,{**row,'team':'DEN'}])['manual_observations'],[])
        drafts=DraftApproval(); token=drafts.preview({'players':pool})['draft_token']
        report=dict(draft_token=token,suggestions=[],uncovered_pool=pool,season_game_report=extra)
        jobs=Mock(); jobs.status.return_value=dict(state='complete',result=report)
        with patch('recovered_identity.approve_bulk') as bulk:
            approve_manual(jobs,drafts,'db','job',True,'123','00-1')
            bulk.assert_called_once_with('db',[dict(provider_id='123',reference_id='00-1',provider_position='LB',position='DL')],True)
            for confirmed,pid,rid in [(False,'123','00-1'),(True,'999','00-1'),(True,'123','00-2')]:
                with self.assertRaises(ValueError): approve_manual(jobs,drafts,'db','job',confirmed,pid,rid)
            pool[0]['team']='DEN'
            with self.assertRaises(ValueError): approve_manual(jobs,drafts,'db','job',True,'123','00-1')
            pool[0]['team']='BUF'; drafts.preview({'players':[]})
            with self.assertRaises(ValueError): approve_manual(jobs,drafts,'db','job',True,'123','00-1')
            self.assertEqual(bulk.call_count,1)
