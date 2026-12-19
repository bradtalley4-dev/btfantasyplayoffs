import unittest,tempfile,csv
from pathlib import Path
from decimal import Decimal as D
from staging import populate
from lifecycle import LifecycleStore
from scoring import BASE
from updates import poll,FileProvider,status

class CorrectionStandings(unittest.TestCase):
 def test_correction_and_failure(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db'; populate(db); s=LifecycleStore(db); y='2099'
   try:
    s.close(y); s.reveal(y); entries=s.public(y); pool={p['id']:p for p in s.pool(y)}
    p=entries[0]['picks']['BUF-O']; pos=pool[p]['pos']; field={'QB':'passing_yards','RB':'rushing_yards','WR':'receiving_yards','TE':'receiving_yards'}[pos]
    path=Path(tmp)/'stats.csv'
    def write(value):
     with path.open('w') as f:
      w=csv.DictWriter(f,fieldnames=['season','season_type','week','game_id','player_id','team','opponent_team',*BASE]); w.writeheader(); row=dict.fromkeys(BASE,0)|dict(season=y,season_type='POST',week=19,game_id='2099_19_BUF_DEN',player_id=p,team='BUF',opponent_team='DEN'); row[field]=value; w.writerow(row)
    def run(): return poll(s,y,FileProvider(path),partial=True)
    write(100); run(); before={x['name']:x for x in s.standings(y)}
    write(110); self.assertEqual(run()['changes']['corrected'],1); after={x['name']:x for x in s.standings(y)}
    for e in entries:
     slot=next((k for k,v in e['picks'].items() if v==p),None); delta=D(10)*D(str(s.rules(y)[pos][field]))*(D('1.25') if slot and slot[:3] in ('AFC','NFC') else 1) if slot else D(0)
     a,b=after[e['name']],before[e['name']]; self.assertEqual(D(str(a['total']))-D(str(b['total'])),delta); self.assertEqual(D(str(a['rounds']['WC']))-D(str(b['rounds']['WC'])),delta); self.assertEqual(a['bonus'],b['bonus'])
     for r in ('DIV','CONF','SB'): self.assertEqual(a['rounds'][r],b['rounds'][r])
    self.assertEqual(run()['changes']['unchanged'],1); self.assertEqual(after,{x['name']:x for x in s.standings(y)})
    path.unlink(); self.assertRaises(OSError,run); self.assertEqual(after,{x['name']:x for x in s.standings(y)}); self.assertIsNotNone(status(s,y)['success'])
   finally: s.db.close()
if __name__=='__main__': unittest.main()
