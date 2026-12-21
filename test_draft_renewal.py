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
    def test_review_window_and_successful_approval(self):
        a=DraftApproval()
        with patch('time.monotonic',return_value=0):
            token=a.preview({'players':[]})['draft_token']
            a.renew(token,review=True)
        with patch('time.monotonic',return_value=3600):
            a.renew(token)
            self.assertEqual(a.with_current(token,lambda: 'approved'),'approved')
        with patch('time.monotonic',return_value=87000):
            self.assertEqual(a.snapshot(token)['players'],[])
            def fail(): raise ValueError('conflict')
            with self.assertRaises(ValueError): a.with_current(token,fail)
        with patch('time.monotonic',return_value=90001):
            with self.assertRaises(ValueError): a.snapshot(token)
