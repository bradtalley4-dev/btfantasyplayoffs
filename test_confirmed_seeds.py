import unittest,tempfile,csv
from pathlib import Path
from pool_draft import playoff_field
class TestSeeds(unittest.TestCase):
 def test_confirmed_seed_snapshot(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'schedule.csv'; q=Path(tmp)/'seeds.csv'
   teams={'AFC':['KC','BAL','CLE','HOU','DEN','CIN','BUF'],'NFC':['DET','DAL','SEA','LAR','SF','NYG','PHI']}
   with p.open('w') as f:
    w=csv.writer(f);w.writerow(['season','game_type','away_team','home_team']);w.writerows((2025,'WC',ts[a-1],ts[h-1]) for ts in teams.values() for a,h in [(7,2),(6,3),(5,4)])
   def write(data):
    with q.open('w') as f:
     w=csv.writer(f);w.writerow(['season','conference','seed','team']);w.writerows(data)
   data=[(2025,c,i,t) for c,ts in teams.items() for i,t in enumerate(ts,1)]
   write(data); self.assertEqual(playoff_field(2025,p,seeds_path=q)['bye_teams'],{'AFC':'KC','NFC':'DET'})
   self.assertRaises(ValueError,playoff_field,2025,p,['MIA','DET'],seeds_path=q)
   write(data[:-1]); self.assertRaises(ValueError,playoff_field,2025,p,seeds_path=q)
   write(data[:-1]+[(2025,'NFC',7,'WAS')]); self.assertRaises(ValueError,playoff_field,2025,p,seeds_path=q)

 def test_download_seed_integration(self):
  from pool_draft import download_draft
  from updates import FileProvider
  with tempfile.TemporaryDirectory() as tmp:
   p,q,r=[Path(tmp)/n for n in ('schedule.csv','seeds.csv','rosters.csv')]
   teams={'AFC':['KC','BAL','CLE','HOU','DEN','CIN','BUF'],'NFC':['DET','DAL','SEA','LAR','SF','NYG','PHI']}
   for path,header,data in [(p,['season','game_type','away_team','home_team'],[(2025,'WC',ts[a-1],ts[h-1]) for ts in teams.values() for a,h in [(7,2),(6,3),(5,4)]]),(q,['season','conference','seed','team'],[(2025,c,i,t) for c,ts in teams.items() for i,t in enumerate(ts,1)]),(r,['season','week','team','gsis_id','full_name','position','status'],[(2025,18,t,t,t,'QB','ACT') for ts in teams.values() for t in ts])]:
    with path.open('w') as f:
     w=csv.writer(f);w.writerow(header);w.writerows(data)
   kwargs=dict(schedule_provider=FileProvider(p),roster_provider=FileProvider(r),seeds_provider=FileProvider(q))
   result=download_draft(2025,18,**kwargs)
   self.assertEqual(result['bye_source'],'confirmed seeds');self.assertEqual(len(result['players']),14);self.assertFalse(result['approved'])
   q.write_text('season,conference,seed,team\n2025,AFC,1,KC\n')
   with self.assertRaises(ValueError): download_draft(2025,18,**kwargs)
