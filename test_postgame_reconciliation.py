import csv,tempfile,unittest
from pathlib import Path
from staging import populate
from lifecycle import LifecycleStore
from scoreboard import save
from scoring import BASE
from reconciliation_store import ReviewStore
from postgame_reconciliation import fetch_and_reconcile
from updates import FileProvider

class PostgameTests(unittest.TestCase):
 def test_fetch_reconcile_and_rollback(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'db'; populate(path); s=LifecycleStore(path); y='2099'; g='2099_19_DEN_BUF'
   try:
    s.close(y); s.reveal(y); p=s.public(y)[0]['picks']['BUF-O']
    save(s,y,dict(game=g,round='WC',home='BUF',away='DEN',status='reported',home_score=20,away_score=10))
    before=s.standings(y); r=ReviewStore(path); r.stage(y,g,p,{'passing_yards':100}); r.close()
    file=Path(tmp)/'stats.csv'; row=dict.fromkeys(BASE,'0'); row.update(season=y,season_type='POST',game_id=g,player_id=p,team='BUF',passing_yards='110')
    def write(row):
     with file.open('w') as f:
      w=csv.DictWriter(f,fieldnames=list(row)); w.writeheader(); w.writerow(row)
    write(row); provider=FileProvider(file)
    self.assertEqual(fetch_and_reconcile(path,y,provider)['changed'],1)
    self.assertEqual(fetch_and_reconcile(path,y,provider)['changed'],0)
    r=ReviewStore(path); old=r.get(y,g,p); r.close()
    self.assertEqual(old['disputes']['passing_yards'],{'live':'100','supplement':'110'})
    write(dict(row,team='DEN'))
    with self.assertRaises(ValueError): fetch_and_reconcile(path,y,provider)
    r=ReviewStore(path); self.assertEqual(r.get(y,g,p),old); r.close()
    self.assertEqual(s.standings(y),before)
   finally: s.db.close()
