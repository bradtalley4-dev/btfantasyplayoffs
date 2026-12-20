import tempfile, unittest
from pathlib import Path
from contextlib import closing
from decimal import Decimal as D
from staging import populate
from lifecycle import LifecycleStore
from scoreboard import save
from scoring import BASE
from reconciliation_store import ReviewStore
from official_publication import inspect,publish
from provisional_dashboard import dashboard

class CorrectionTest(unittest.TestCase):
 def test_downward_correction(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'db'; populate(path,1)
   with closing(LifecycleStore(path).db) as db:
    s=LifecycleStore.__new__(LifecycleStore); s.db=db
    with closing(ReviewStore(path)) as r:
     y='2099'; g='game'; s.close(y); s.reveal(y)
     p=s.public(y)[0]['picks']['BUF-O']
     save(s,y,dict(game=g,round='WC',home='BUF',away='DEN',status='final',home_score=20,away_score=10))
     z=dict.fromkeys(BASE,0); old=dict(z,rushing_yards=100); new=dict(z,rushing_yards=80)
     kw=dict(confirmed=True,coverage_reviewed=True,reason='Synthetic correction test')
     r.stage(y,g,p,old,old); publish(s,y,g,inspect(s,y,g)['token'],**kw)
     before=s.standings(y); stale=inspect(s,y,g)['token']
     snap=r.stage(y,g,p,old,new)
     self.assertFalse(inspect(s,y,g)['ready'])
     self.assertEqual(s.standings(y),before)
     r.decide(y,g,p,snap['revision'],'rushing_yards','supplement','Corrected box score')
     with self.assertRaisesRegex(ValueError,'Stale'): publish(s,y,g,stale,**kw)
     expected=dashboard(s,path,y)['entries'][0]['total']
     self.assertEqual(publish(s,y,g,inspect(s,y,g)['token'],**kw)['changed'],1)
     self.assertEqual(D(str(s.standings(y)[0]['total'])),D(expected))
     self.assertEqual(D(str(before[0]['total']))-D(expected),D(2))
     self.assertEqual(publish(s,y,g,inspect(s,y,g)['token'],**kw)['changed'],0)
