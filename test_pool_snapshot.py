import unittest
from pool_draft import DraftApproval
class SnapshotTest(unittest.TestCase):
    def test_snapshot_is_private_and_stale_token_rejected(self):
        a=DraftApproval(); d=a.preview({'players':[{'id':'p','status':'ACT'}]})
        snap=a.snapshot(d['draft_token']); snap['players'].clear()
        self.assertEqual(len(a.snapshot(d['draft_token'])['players']),1)
        a.preview({'players':[]})
        with self.assertRaises(ValueError): a.snapshot(d['draft_token'])
