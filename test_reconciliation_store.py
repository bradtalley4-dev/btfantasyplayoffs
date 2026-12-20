import unittest, tempfile, sqlite3
from pathlib import Path
from reconciliation_store import ReviewStore
class ReviewTests(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'review.db'; self.s=ReviewStore(self.path)
 def tearDown(self): self.s.close(); self.tmp.cleanup()
 def test_identity_persists(self):
    with self.assertRaises(ValueError): self.s.approve_mapping('bdl','1','p')
    self.s.approve_mapping('bdl','1','p',confirmed=True)
    self.s.close(); self.s=ReviewStore(self.path)
    self.assertEqual(self.s.mapping('bdl'),{'1':'p'})
    with self.assertRaises(ValueError): self.s.approve_mapping('bdl','1','q',confirmed=True)
    with self.assertRaises(sqlite3.IntegrityError): self.s.approve_mapping('bdl','2','p',confirmed=True)
 def test_revision_and_review(self):
    args=('2025','g','p'); live={'def_tackles_solo':4}; post={'def_tackles_solo':3}
    a=self.s.stage(*args,live,post); self.assertEqual(a['revision'],1)
    b=self.s.decide(*args,1,'def_tackles_solo','supplement','Reviewed box score'); self.assertEqual(b['decisions']['def_tackles_solo']['value'],'3')
    self.assertEqual(self.s.stage(*args,live,post)['revision'],1)
    c=self.s.stage(*args,{'def_tackles_solo':5},post); self.assertEqual(c['revision'],2); self.assertEqual(c['decisions'],{})
    with self.assertRaises(ValueError): self.s.decide(*args,1,'def_tackles_solo','live','old')
 def test_no_official_tables(self):
    self.s.stage('2025','g','p',{'def_tds':2})
    self.assertIsNone(self.s.get('2025','g','p')['values']['def_tds'])
    self.assertFalse(self.s.get('2025','g','p')['official'])
    self.assertIsNone(self.s.db.execute("SELECT name FROM sqlite_master WHERE name='stat'").fetchone())
