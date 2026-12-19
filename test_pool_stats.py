import unittest,csv,tempfile,time
from pathlib import Path
from scoring import BASE
from pool_stats import enrich
from lifecycle import LifecycleStore
class TestReference(unittest.TestCase):
 def test_reference(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'stats.csv'; fields=['season','season_type','week','player_id','game_id']+list(BASE)
   with path.open('w') as f:
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
    for week,kind,yards in [(1,'REG',100),(2,'REG',200),(19,'POST',900)]:
     w.writerow(dict(season='2025',season_type=kind,week=week,player_id='x',game_id=str(week),passing_yards=yards))
   d=dict(season='2025',week=18,players=[dict(id='x',name='X',team='BUF',pos='QB'),dict(id='z',name='Z',team='BUF',pos='DB')]);enrich(d,path)
   self.assertEqual(d['players'][0]['reference_ppg'],6);self.assertEqual(d['players'][0]['reference_games'],2);self.assertIsNone(d['players'][1]['reference_ppg'])
   s=LifecycleStore(':memory:');s.create('2025',time.time()+1000,'BAL BUF CIN DEN HOU KC PIT ATL CHI DAL DET GB PHI SEA'.split(),d['players']);self.assertEqual(s.pool('2025')[0]['reference_ppg'],6);self.assertEqual(s.db.execute('SELECT count(*) FROM stat').fetchone()[0],0)
