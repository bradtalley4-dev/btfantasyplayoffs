import tempfile,unittest
from pathlib import Path
from staging import populate
from lifecycle import LifecycleStore
from scoreboard import save
from scoring import BASE
from reconciliation_store import ReviewStore
from official_publication import inspect,publish
class PublicationTest(unittest.TestCase):
 def test_review_and_stale_guard(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'db'; populate(path); s=LifecycleStore(path); r=ReviewStore(path)
   try:
    y='2099'; g='game'; s.close(y); s.reveal(y); p=s.public(y)[0]['picks']['BUF-O']
    save(s,y,dict(game=g,round='WC',home='BUF',away='DEN',status='final',home_score=20,away_score=10))
    zero=dict.fromkeys(BASE,0); r.stage(y,g,p,zero,zero); a=inspect(s,y,g); self.assertTrue(a['ready']); self.assertTrue(a['absent']); self.assertEqual(set(a['absent']),{d['id'] for d in a['absent_details']}); self.assertGreater(a['selected_absent_count'],0); self.assertTrue(all(d['name'] and d['team'] for d in a['absent_details']))
    with self.assertRaises(ValueError): publish(s,y,g,a['token'])
    vals=dict(zero,rushing_yards=100); r.stage(y,g,p,vals,vals)
    kw=dict(confirmed=True,coverage_reviewed=True,reason='Reviewed box score')
    with self.assertRaises(ValueError): publish(s,y,g,a['token'],**kw)
    self.assertEqual(s.db.execute('SELECT count(*) FROM stat').fetchone()[0],0)
    a=inspect(s,y,g); self.assertEqual(publish(s,y,g,a['token'],**kw)['changed'],1)
    self.assertEqual(publish(s,y,g,inspect(s,y,g)['token'],**kw)['changed'],0)
    r.stage(y,g,p,dict(vals,rushing_yards=90),vals); a=inspect(s,y,g); self.assertFalse(a['ready'])
    with self.assertRaises(ValueError): publish(s,y,g,a['token'],**kw)
   finally: r.close(); s.db.close()
