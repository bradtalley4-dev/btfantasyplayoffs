import csv,tempfile,unittest
from pathlib import Path
from isolated_live_test import run
from updates import FileProvider
from lifecycle import AFC,NFC

class IsolatedLive(unittest.TestCase):
 def test_reviewed_and_unreviewed(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'stats.csv'; game='2025_19_BUF_JAX'
   teams=['BUF','JAX']+sorted((AFC|NFC)-{'BUF','JAX'})[:12]
   with path.open('w') as f:
    w=csv.DictWriter(f,fieldnames=['season','season_type','game_id','player_id','player_display_name','position','team']); w.writeheader()
    for t in teams:
     for pos in ('QB','LB'):
      w.writerow(dict(season=2025,season_type='POST',game_id=game if t in ('BUF','JAX') else '2025_19_'+t+'_BUF',player_id=t+pos,player_display_name=t+' '+pos,position=pos,team=t))
   with path.open('a') as f:
    f.write('2025,POST,'+game+',BUFOT,BUF OT,OT,BUF\n')
   class Fake:
    def find_game(self,g): return '10'
    def game_stats(self,g): return [dict(player_id='1',game_id='10',team='BUF',player_name='BUF QB',stats={'passing_yards':100}),dict(player_id='2',game_id='10',team='JAX',player_name='JAX LB',stats={'def_sacks':1}),dict(player_id='3',game_id='10',team='BUF',player_name='BUF OT',position='OT',stats={})]
   args=(2025,game,FileProvider(path)); a=run(*args,client=Fake()); self.assertFalse(a['matched_test_exercised']); self.assertEqual(len(a['mapping_suggestions']),2)
   self.assertEqual(a['unmatched_identity_details'][0]['reason'],'Outside eligible reference positions')
   b=run(*args,client=Fake(),reviewed={'1':'BUFQB'}); self.assertEqual(b['first']['matched'],1); self.assertEqual(b['first']['changed'],1); self.assertEqual(b['repeat_changes'],0); self.assertFalse(b['official_database_changed'])
   with self.assertRaises(ValueError): run(*args,client=Fake(),reviewed={'1':'JAXLB'})
