import unittest,sqlite3,tempfile
from pathlib import Path
from lifecycle import LifecycleStore
from staging import populate
from browser_test import create_completed
import participant_admin as pa
class ParticipantAdmin(unittest.TestCase):
 def test_management(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'db';populate(p,1);s=LifecycleStore(p)
   try:
    rows=pa.bulk(s,'2099',['Alice','Bob']);s.save_draft(rows[0]['token'],{}, {},0)
    with self.assertRaises(sqlite3.IntegrityError):pa.bulk(s,'2099',['Charlie','alice'])
    self.assertNotIn('Charlie',[r['name'] for r in pa.participants(s,'2099')])
    self.assertEqual(next(r for r in pa.participants(s,'2099') if r['name']=='Alice')['status'],'In progress')
    r=create_completed(s,'private');old=s.receipt(r['token']);s.close('2099');new=pa.recover(s,'2099',r['name'])
    self.assertEqual(old,s.receipt(new))
    with self.assertRaises(PermissionError):s.receipt(r['token'])
    with self.assertRaises(ValueError):pa.bulk(s,'2099',['Late'])
    pa.rename(s,'2099','Bob','Robert');self.assertIn('Robert',[r['name'] for r in pa.participants(s,'2099')])
   finally:s.db.close()
