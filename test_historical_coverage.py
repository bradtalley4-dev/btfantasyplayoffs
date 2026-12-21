import csv,tempfile,unittest
from decimal import Decimal
from pathlib import Path
from historical_coverage import audit
from scoring import BASE
class CoverageTest(unittest.TestCase):
    def test_exposure(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'stats.csv'
            rows=[dict.fromkeys(BASE,'0') for _ in range(3)]
            for i,r in enumerate(rows): r.update(season='2025',season_type='POST',game_id='g',player_id=str(i),team='BUF')
            rows[0]['passing_tds']='1'; rows[1]['passing_interceptions']='1'
            with p.open('w') as f:
                w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
            pool=[dict(id=str(i),name=str(i),team='BUF',pos='QB') for i in range(3)]
            a=audit(p,2025,pool,{'10':'0'})
            self.assertEqual((a['scoring_rows'],a['mapped_scoring_rows'],Decimal(a['unmapped_absolute_points'])),(2,1,Decimal('2')))
            self.assertFalse(a['provider_stats_verified'])
            self.assertEqual(a['unmapped_scoring_rows'][0]['player_id'],'1')
            self.assertEqual(Decimal(a['unmapped_scoring_rows'][0]['points']),Decimal('-2'))
            full=audit(p,2025,pool,{'10':'0','11':'1'})
            self.assertEqual(full['mapped_scoring_rows'],2)
            self.assertEqual(full['unmapped_scoring_rows'],[])
            with self.assertRaises(ValueError): audit(p,2024,pool,{})
            with self.assertRaises(ValueError): audit(p,2025,[dict(pool[0],team='KC'),*pool[1:]],{})
            with self.assertRaises(ValueError): audit(p,2025,pool+[pool[0]],{})
            with self.assertRaises(ValueError): audit(p,2025,pool,{'10':'0','11':'0'})
