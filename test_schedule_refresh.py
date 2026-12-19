import tempfile,unittest
from pathlib import Path
from staging import populate
from lifecycle import LifecycleStore
from active_updates import refresh_schedule
from updates import FileProvider
from scoreboard import games,save
class ScheduleRefresh(unittest.TestCase):
 def test_atomic_repeat_and_preserve(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db'; populate(db); p=Path(tmp)/'schedule.csv'
   header='season,game_type,week,away_team,home_team,away_score,home_score,game_id,result\n'
   row='2099,WC,19,BUF,BAL,10,20,2099_19_BUF_BAL,10\n'
   p.write_text(header+row); provider=FileProvider(p)
   self.assertEqual(refresh_schedule(db,'2099',provider)['applied'],1)
   self.assertEqual(refresh_schedule(db,'2099',provider)['applied'],0)
   s=LifecycleStore(db); g=games(s,'2099')[0]; self.assertEqual(g['status'],'reported'); self.assertEqual(g['home_score'],20)
   p.write_text(header+row.replace('10,20','10,21').replace(',10\n',',11\n')); self.assertEqual(refresh_schedule(db,'2099',provider)['applied'],1)
   self.assertEqual(games(s,'2099')[0]['home_score'],21)
   from integrity import review
   self.assertFalse(review(s,'2099')['ready'])
   p.write_text(header+row)
   save(s,'2099',dict(g,status='final',home_score=20,away_score=10)); s.db.close()
   self.assertEqual(refresh_schedule(db,'2099',provider)['applied'],0)
   p.write_text(header+row+'2099,WC,19,CIN,DEN,,,2099_19_CIN_DEN,\n2099,WC,19,CIN,HOU,,,2099_19_CIN_HOU,\n')
   with self.assertRaises(ValueError): refresh_schedule(db,'2099',provider)
   s=LifecycleStore(db); self.assertEqual(len(games(s,'2099')),1); self.assertEqual(games(s,'2099')[0]['status'],'final'); s.db.close()
if __name__=='__main__': unittest.main()
