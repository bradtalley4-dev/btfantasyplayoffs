import unittest,tempfile,csv
from pathlib import Path
from pool_draft import draft, download_draft
from updates import FileProvider
class TestDraft(unittest.TestCase):
 def test_draft(self):
  with tempfile.TemporaryDirectory() as d:
   s=Path(d)/'s.csv';r=Path(d)/'r.csv'
   teams='BUF BAL CIN CLE DEN HOU PHI DAL NYG SEA SF LAR'.split()
   with s.open('w') as f:
    w=csv.writer(f);w.writerow(['season','game_type','away_team','home_team']);w.writerows([['2025','WC',a,b] for a,b in zip(teams[::2],teams[1::2])])
   with r.open('w') as f:
    w=csv.writer(f);w.writerow(['season','week','team','gsis_id','full_name','position','status']);w.writerows([['2025',18,t,t+p,t+p,p,'ACT'] for t in teams+['KC','DET'] for p in ['QB','DE']]);w.writerow(['2025',18,'BUF','BUFQB','Conflict','WR','ACT']);w.writerow(['2025',17,'BUF','old','Old','QB','ACT'])
   with self.assertRaises(ValueError): draft(2025,18,s,r)
   x=draft(2025,18,s,r,['KC','DET']);self.assertEqual(len(x['teams']),14);self.assertEqual(len(x['players']),27);self.assertFalse(x['approved']);self.assertTrue(x['warnings']);self.assertNotIn('old',[p['id'] for p in x['players']])

   downloaded=download_draft(2025,18,["KC","DET"],schedule_provider=FileProvider(s),roster_provider=FileProvider(r))
   self.assertEqual(downloaded.pop("historical_games"),[])
   self.assertIn("unavailable",downloaded.pop("historical_games_warning"))
   self.assertEqual(x,downloaded)
   with self.assertRaises(ValueError): download_draft(2025,18,["KC","BUF"],schedule_provider=FileProvider(s),roster_provider=FileProvider(r))
