import tempfile,unittest
from pathlib import Path
from staging import populate
from lifecycle import LifecycleStore
from browser_test import create_invitation
class BrowserTest(unittest.TestCase):
 def test_invitation(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'test.db';populate(p,1);s=LifecycleStore(p)
   try:
    with self.assertRaises(PermissionError):create_invitation(s,'')
    a=create_invitation(s,'private');b=create_invitation(s,'private')
    self.assertNotEqual(a['token'],b['token']);self.assertEqual(s.read_draft(a['token'])['revision'],0)
    self.assertEqual(s.db.execute('SELECT count(*) FROM entry').fetchone()[0],1)
    s.close('2099')
    with self.assertRaises(ValueError):create_invitation(s,'private')
   finally:s.db.close()
 def test_completed(self):
  from browser_test import create_completed
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'test.db';populate(p,1);s=LifecycleStore(p)
   try:
    with self.assertRaises(PermissionError):create_completed(s,'')
    r=create_completed(s,'private');receipt=s.receipt(r['token'])
    self.assertEqual(len(set(receipt['picks'].values())),32)
    self.assertEqual(len(receipt['pred']),2)
    self.assertEqual(s.public('2099'),[])
    self.assertEqual(s.db.execute('SELECT count(*) FROM entry').fetchone()[0],2)
    s.close('2099')
    with self.assertRaises(ValueError):create_completed(s,'private')
   finally:s.db.close()
