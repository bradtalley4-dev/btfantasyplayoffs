import tempfile, unittest, sqlite3
from pathlib import Path
from contextlib import closing
from staging import populate
from lifecycle import LifecycleStore
from browser_test import create_completed, create_invitation
from scheduled_backup import run
from backup import copy_database

class BackupRecovery(unittest.TestCase):
 def test_restore_full_database(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); db=root/'original.db'; populate(db,1)
   s=LifecycleStore(db)
   try:
    token=create_completed(s,'private')['token']; draft=create_invitation(s,'private')['token']
    receipt=s.receipt(token); pending=s.read_draft(draft)
    snapshot=run(db,root/'backups')
    with self.assertRaises(FileExistsError): copy_database(db,snapshot)
    restored=root/'restored.db'; copy_database(snapshot,restored)
    with closing(sqlite3.connect(snapshot)) as a, closing(sqlite3.connect(restored)) as b:
     self.assertEqual(list(a.iterdump()),list(b.iterdump()))
    r=LifecycleStore(restored)
    try:
     self.assertEqual(r.receipt(token),receipt); self.assertEqual(r.read_draft(draft),pending)
     self.assertEqual(r.public('2099'),[])
    finally:r.db.close()
   finally:s.db.close()
 def test_invalid_source(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); source=root/'bad.db'; source.write_text('not sqlite'); dest=root/'copy.db'
   with self.assertRaises(sqlite3.DatabaseError):copy_database(source,dest)
   self.assertFalse(dest.exists())
