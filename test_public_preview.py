import unittest
from unittest.mock import Mock,patch
from public_preview import public_preview
class PublicPreviewTests(unittest.TestCase):
 def test_disabled_and_archived(self):
    s=Mock(); s.archived.return_value=True
    with patch('public_preview.dashboard') as d:
        self.assertEqual(public_preview(s,'x','2025'),{'enabled':False})
        self.assertEqual(public_preview(s,'x','2025',True),{'enabled':False}); d.assert_not_called()
 def test_privacy(self):
    s=Mock(); s.archived.return_value=False
    with patch('public_preview.dashboard',return_value={'revealed':False,'entries':[]}):
        self.assertEqual(public_preview(s,'x','2025',True)['entries'],[])
    with patch('public_preview.dashboard',return_value={'revealed':True,'entries':[dict(name='A',rounds={},bonus='0',total='2',ranks={},pending=[('g','p')],secret='private')]}):
        row=public_preview(s,'x','2025',True)['entries'][0]; self.assertEqual(row['pending_count'],1); self.assertNotIn('pending',row); self.assertNotIn('secret',row)
