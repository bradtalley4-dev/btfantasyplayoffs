import unittest
from unittest.mock import patch
from pool_draft import DraftApproval

class RenewalTest(unittest.TestCase):
    def test_progress_renews_without_reviving_expired_draft(self):
        a=DraftApproval()
        with patch('time.monotonic',return_value=0):
            token=a.preview({'players':[]})['draft_token']
        with patch('time.monotonic',return_value=1700):
            a.renew(token)
        with patch('time.monotonic',return_value=1900):
            self.assertEqual(a.snapshot(token)['players'],[])
        with patch('time.monotonic',return_value=3501):
            with self.assertRaises(ValueError): a.renew(token)
    def test_replaced_token_cannot_renew(self):
        a=DraftApproval(); old=a.preview({'players':[]})['draft_token']
        new=a.preview({'players':[]})['draft_token']
        with self.assertRaises(ValueError): a.renew(old)
        a.renew(new)
