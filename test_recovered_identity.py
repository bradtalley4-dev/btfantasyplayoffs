import unittest
from unittest.mock import Mock, patch
from pool_draft import DraftApproval
from recovered_identity import approve_recovered

class RecoveredIdentityTest(unittest.TestCase):
    def setUp(self):
        self.drafts=DraftApproval()
        token=self.drafts.preview({'players':[]})['draft_token']
        self.jobs=Mock()
        self.jobs.status.return_value={'state':'complete','result':{'draft_token':token,'suggestions':[{'provider_id':'1','reference_id':'00-1'}]}}
    @patch('recovered_identity.approve_bulk')
    def test_approval_uses_server_report(self, bulk):
        approve_recovered(self.jobs,self.drafts,'db','job',True)
        bulk.assert_called_once_with('db',[{'provider_id':'1','reference_id':'00-1'}],True)
    @patch('recovered_identity.approve_bulk')
    def test_reject_stale_unconfirmed_or_incomplete(self, bulk):
        with self.assertRaises(ValueError): approve_recovered(self.jobs,self.drafts,'db','job',False)
        self.jobs.status.return_value['state']='running'
        with self.assertRaises(ValueError): approve_recovered(self.jobs,self.drafts,'db','job',True)
        self.jobs.status.return_value['state']='complete'
        self.drafts.preview({'players':[]})
        with self.assertRaises(ValueError): approve_recovered(self.jobs,self.drafts,'db','job',True)
        bulk.assert_not_called()
