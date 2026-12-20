import tempfile, unittest
from pathlib import Path
from staging import populate
from lifecycle import LifecycleStore
from reconciliation_store import ReviewStore
from live_reconciliation import refresh
class LiveRefreshTests(unittest.TestCase):
 def test_refresh(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'db'; populate(path); s=LifecycleStore(path); y='2099'; g='2099_19_DEN_BUF'
   try:
    s.close(y); s.reveal(y)
    p=s.public(y)[0]['picks']['BUF-O']; s.record(y,g,'WC','BUF','DEN',p,{'passing_yards':100}); before=s.standings(y)
    r=ReviewStore(path); r.approve_mapping('bdl','1',p,confirmed=True); r.close()
    class Fake:
     def find_game(self,g): return '10'
     def game_stats(self,g): return [dict(player_id='1',game_id='10',team='BUF',stats={'passing_tds':2}),dict(player_id='2',game_id='10',team='DEN',stats={})]
    a=refresh(path,y,g,client=Fake()); self.assertEqual((a['matched'],a['changed'],len(a['unresolved'])),(1,1,1))
    self.assertEqual(refresh(path,y,g,client=Fake())['changed'],0)
    self.assertEqual(s.standings(y),before)
   finally: s.db.close()
