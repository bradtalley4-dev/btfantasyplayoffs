import tempfile, unittest, time
from pathlib import Path
from lifecycle import LifecycleStore
from staging import populate
from browser_test import create_completed
class InvitationManagement(unittest.TestCase):
 def test_rotate(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'db';populate(p,1);s=LifecycleStore(p)
   try:
    old=s.invite('2099','Pending');s.save_draft(old,{}, {},0)
    new=s.rotate_invitation('2099','pending')
    self.assertNotEqual(old,new)
    with self.assertRaises(PermissionError):s.read_draft(old)
    self.assertEqual(s.read_draft(new)['revision'],1)
    r=create_completed(s,'private')
    with self.assertRaises(ValueError):s.rotate_invitation('2099',r['name'])
    self.assertEqual(len(s.receipt(r['token'])['picks']),32)
    s.close('2099')
    with self.assertRaises(ValueError):s.rotate_invitation('2099','Pending')
    with self.assertRaises(ValueError):s.invite('2099','Late')
   finally:s.db.close()
