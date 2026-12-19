import unittest
from pathlib import Path
from provider_workflow import run
from provider_diagnostic import reference
from updates import FileProvider
class WorkflowTest(unittest.TestCase):
 def test_historical(self):
    path=Path('/mnt/data/stats_player_week_2025.csv')
    if not path.exists(): self.skipTest('Historical fixture not installed')
    ref=reference(path,2025); (game,p),r=next(iter(ref.items()))
    class Fake:
     def game_stats(self,g): return [dict(game_id=g,player_id='1',team=r['team'],position=r['position'],stats={})]
    d=run(2025,game,'7',{'1':p},client=Fake(),source=FileProvider(path))
    self.assertEqual(d['counts']['matched'],1);self.assertFalse(d['official_database_changed']);self.assertIsNone(d['differences'][0]['point_delta'])
    d=run(2025,game,'7',{},client=Fake(),source=FileProvider(path));self.assertEqual(len(d['unresolved']),1)
 def test_invalid(self):
    with self.assertRaises(ValueError): run(2025,'wrong','7',{})
