import unittest,tempfile,csv,time,json
from pathlib import Path
from lifecycle import LifecycleStore
from scoring import BASE
from updates import poll,FileProvider,status
class Incremental(unittest.TestCase):
 def test_cycle(self):
  with tempfile.TemporaryDirectory() as tmp:
   s=LifecycleStore(':memory:'); y='2025'; teams='BAL BUF CIN DEN HOU KC PIT ATL CHI DAL DET GB PHI SEA'.split(); s.create(y,time.time()+100,teams,[dict(id='p',name='P',team='BUF',pos='QB'),dict(id='q',name='Q',team='BUF',pos='QB')]); path=Path(tmp)/'stats.csv'
   def write(rows):
    with path.open('w') as f:
     w=csv.DictWriter(f,fieldnames=['season','season_type','week','game_id','player_id','team','opponent_team',*BASE]); w.writeheader()
     for p,v in rows:w.writerow(dict.fromkeys(BASE,0)|dict(season=y,season_type='POST',week=19,game_id='2025_19_BUF_DEN',player_id=p,team='BUF',opponent_team='DEN',passing_yards=v))
   def run():return poll(s,y,FileProvider(path),partial=True)['changes']
   write([('p',100),('q',50)]); self.assertEqual(run(),dict(new=2,corrected=0,unchanged=0)); self.assertEqual(run(),dict(new=0,corrected=0,unchanged=2))
   write([('p',110)]); self.assertEqual(run(),dict(new=0,corrected=1,unchanged=0)); self.assertEqual(dict((p,json.loads(v)['passing_yards']) for p,v in s.db.execute('SELECT player,values_json FROM stat')),{'p':110,'q':50})
   write([('p',120),('p',130)]); self.assertRaises(ValueError,run); self.assertEqual(status(s,y)['error'],'ValueError'); self.assertEqual(json.loads(s.db.execute("SELECT values_json FROM stat WHERE player='p'").fetchone()[0])['passing_yards'],110); s.db.close()
if __name__=='__main__':unittest.main()
