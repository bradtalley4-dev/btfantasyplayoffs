import unittest,tempfile,sqlite3
from pathlib import Path
from contextlib import closing
from scheduled_backup import run
class Retention(unittest.TestCase):
 def test_retention(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t); db=root/'source.db'; folder=root/'snapshots'; folder.mkdir()
   with closing(sqlite3.connect(db)) as c: c.execute('create table sample(x)'); c.commit()
   manual=folder/'manual.db'; manual.write_text('keep'); link=folder/'competition-20000101T000000Z-12345678.db'; link.symlink_to(manual)
   for _ in range(4): latest=run(db,folder,2)
   self.assertTrue(latest.exists()); self.assertTrue(link.is_symlink()); self.assertEqual(manual.read_text(),'keep'); self.assertEqual(len([p for p in folder.glob('competition-*.db') if not p.is_symlink()]),2)
   with self.assertRaises(ValueError): run(db,folder,1)
   db.write_text('invalid')
   before=set(folder.iterdir())
   with self.assertRaises(sqlite3.DatabaseError): run(db,folder,2)
   self.assertEqual(before,set(folder.iterdir()))
 def test_default_no_deletion(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t); db=root/'source.db'
   with closing(sqlite3.connect(db)) as c: c.execute('create table sample(x)'); c.commit()
   for _ in range(3): run(db,root/'snapshots')
   self.assertEqual(len(list((root/'snapshots').glob('*.db'))),3)
