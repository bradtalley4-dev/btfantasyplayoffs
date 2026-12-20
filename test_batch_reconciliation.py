import unittest
from unittest.mock import patch, Mock
import tempfile
from pathlib import Path
from staging import populate
from lifecycle import LifecycleStore
from batch_reconciliation import refresh_batch

class BatchTests(unittest.TestCase):
    @patch('batch_reconciliation.games')
    def test_batch(self, games):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        path=Path(tmp.name)/'db'; populate(path); store=LifecycleStore(path)
        store.close('2099'); store.db.close()
        games.return_value=[dict(game=str(i),status=status) for i,status in enumerate(['live','scheduled','final','halftime','unknown'])]
        client=object(); run=Mock(side_effect=[ValueError('secret'),{'changed':1}])
        result=refresh_batch(path,2099,client=client,limit=2,refresh_one=run)
        self.assertEqual(result['failed'],1)
        self.assertEqual(result['deferred'],['3'])
        self.assertEqual(result['skipped'],['1','4'])
        self.assertEqual(result['results'][0]['error'],'ValueError')
        self.assertTrue(result['results'][1]['ok'])
        self.assertFalse(result['official'])
        self.assertEqual(run.call_count,2)
    def test_limit(self):
        with self.assertRaises(ValueError): refresh_batch('db',2025,limit=14)
