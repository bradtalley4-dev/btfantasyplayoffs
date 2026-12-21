import tempfile, unittest
from pathlib import Path
from unittest.mock import patch, Mock
from pool_draft import DraftApproval
from recovered_identity import approve_recovered
from registry_workflow import merged

class RecoveryPersistenceTest(unittest.TestCase):
    def test_recovery_and_database_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'test.db'); drafts=DraftApproval(); jobs=Mock()
            with patch('time.monotonic',return_value=0):
                token=drafts.preview({'players':[]})['draft_token']; drafts.renew(token,review=True)
                jobs.status.return_value={'state':'complete','result':{'draft_token':token,'suggestions':[{'provider_id':'1','reference_id':'00-1'}]}}
                approve_recovered(jobs,drafts,path,'job',True)
            with patch('time.monotonic',return_value=90000):
                with self.assertRaises(ValueError): drafts.snapshot(token)
                jobs.status.return_value['result']['suggestions']=[{'provider_id':'2','reference_id':'00-2'}]
                approve_recovered(jobs,drafts,path,'job',True)
                self.assertEqual(merged(path,{}),{'1':'00-1','2':'00-2'})
                jobs.status.return_value['result']['suggestions']=[{'provider_id':'3','reference_id':'00-1'}]
                with self.assertRaises(ValueError): approve_recovered(jobs,drafts,path,'job',True)
                self.assertEqual(merged(path,{}),{'1':'00-1','2':'00-2'})
            with patch('time.monotonic',return_value=262801):
                with self.assertRaises(ValueError): approve_recovered(jobs,drafts,path,'job',True)
    def test_unreviewed_expiry(self):
        drafts=DraftApproval()
        with patch('time.monotonic',return_value=0): token=drafts.preview({'players':[]})['draft_token']
        with patch('time.monotonic',return_value=1801):
            with self.assertRaises(ValueError): drafts.with_current(token,lambda: None)
