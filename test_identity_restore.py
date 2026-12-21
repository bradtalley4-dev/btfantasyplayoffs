import unittest,tempfile,sqlite3
from pathlib import Path
from contextlib import closing
from registry_workflow import approve_bulk
from identity_restore import read_backup,preview,restore
class RestoreTest(unittest.TestCase):
 def test_restore(self):
  with tempfile.TemporaryDirectory() as d:
   src,dst=[str(Path(d)/x) for x in ('src.db','dst.db')]
   approve_bulk(src,[dict(provider_id='1',reference_id='00-a'),dict(provider_id='2',reference_id='00-b')],True)
   with closing(sqlite3.connect(dst)) as db:
    with db: db.execute('CREATE TABLE unrelated(value)'); db.execute('INSERT INTO unrelated VALUES (42)')
   m=read_backup(src)
   self.assertEqual(preview(dst,m)['new'],2)
   with self.assertRaises(ValueError): restore(dst,m)
   self.assertEqual(restore(dst,m,True)['new'],2)
   self.assertEqual(restore(dst,m,True)['new'],0)
   with self.assertRaises(ValueError): restore(dst,{'3':'00-a','4':'00-d'},True)
   self.assertEqual(preview(dst,{'4':'00-d'})['new'],1)
   with closing(sqlite3.connect(dst)) as db: self.assertEqual(db.execute('SELECT value FROM unrelated').fetchone(),(42,))
