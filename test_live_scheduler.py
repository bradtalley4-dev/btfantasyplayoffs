import unittest, tempfile, fcntl, threading
from pathlib import Path
from unittest.mock import Mock
from live_scheduler import run, loop

class SchedulerTests(unittest.TestCase):
    def test_shared_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'db'; batch=Mock(return_value={'official':False})
            with open(str(db)+'.update.lock','a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                self.assertTrue(run(db,'2025',batch=batch)['busy'])
                batch.assert_not_called()
            self.assertFalse(run(db,'2025',batch=batch)['official'])
            batch.assert_called_once_with(db,'2025',limit=13)
    def test_validation_and_stop(self):
        with self.assertRaises(ValueError): run('db','2099')
        stop=threading.Event(); stop.set(); refresh=Mock()
        loop('db','2025',300,stop,refresh=refresh); refresh.assert_not_called()
        with self.assertRaises(ValueError): loop('db','2025',299,stop)
    def test_persistent_report(self):
        from live_scheduler import status
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'db'
            self.assertEqual(status(db,'2025')['report'],{})
            run(db,'2025',batch=Mock(return_value={'eligible':1,'failed':0,'results':[]}))
            first=status(db,'2025')['report']['last_success']
            self.assertTrue(first)
            with self.assertRaises(RuntimeError):
                run(db,'2025',batch=Mock(side_effect=RuntimeError('secret')))
            report=status(db,'2025')['report']
            self.assertEqual(report['last_success'],first)
            self.assertEqual(report['error'],'RuntimeError')
            self.assertEqual(status(db,'2024')['report'],{})
    def test_postgame_opt_in_and_failure_isolation(self):
        from unittest.mock import patch
        from live_scheduler import status
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'db'
            batch=Mock(side_effect=lambda *a,**k: {'eligible':1,'failed':0,'results':[],'official':False})
            supplement=Mock(return_value={'matched':2,'changed':1,'official':False})
            due=Mock(return_value=True)
            with patch.dict('os.environ',{'BT_AUTO_POSTGAME_RECONCILE':'0','BT_AUTO_LIVE_GAME_STATUS':'0'}):
                run(db,'2025',batch=batch,supplement=supplement,due=due)
                supplement.assert_not_called(); due.assert_not_called()
            with patch.dict('os.environ',{'BT_AUTO_POSTGAME_RECONCILE':'1','BT_AUTO_LIVE_GAME_STATUS':'0'}):
                due.return_value=False
                run(db,'2025',batch=batch,supplement=supplement,due=due)
                supplement.assert_not_called()
                due.return_value=True
                result=run(db,'2025',batch=batch,supplement=supplement,due=due)
                self.assertTrue(result['postgame']['ok'])
                supplement.assert_called_once_with(db,'2025')
                supplement.side_effect=RuntimeError('secret')
                result=run(db,'2025',batch=batch,supplement=supplement,due=due)
                self.assertFalse(result['postgame']['ok'])
                self.assertFalse(result['official'])
                self.assertEqual(status(db,'2025')['report']['postgame']['error'],'RuntimeError')
