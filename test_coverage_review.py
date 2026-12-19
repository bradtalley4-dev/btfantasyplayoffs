import tempfile,unittest
from pathlib import Path
from staging import populate
from lifecycle import LifecycleStore
from scoreboard import save
from coverage_review import coverage
class CoverageTest(unittest.TestCase):
 def test_missing_selected_and_scheduled(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db';populate(db);s=LifecycleStore(db);y='2099'
   try:
    s.close(y);s.reveal(y)
    p=s.public(y)[0]['picks']['BUF-O']
    game=dict(game='test',round='WC',home='BUF',away='DEN',status='scheduled')
    save(s,y,game);self.assertEqual(coverage(s,y)['games'],[])
    save(s,y,dict(game,status='reported',home_score=21,away_score=10))
    report=coverage(s,y);self.assertGreater(report['selected_missing_count'],0)
    self.assertTrue(any(x['id']==p and x['entries_affected']>0 for x in report['games'][0]['missing']))
    s.record(y,'test','WC','BUF','DEN',p,{})
    self.assertEqual(coverage(s,y)['missing_count'],report['missing_count']-1)
   finally:s.db.close()
