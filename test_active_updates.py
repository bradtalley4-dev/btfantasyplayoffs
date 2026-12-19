import unittest,tempfile,fcntl,threading
from pathlib import Path
from unittest.mock import patch
from staging import populate
from lifecycle import LifecycleStore
from active_updates import refresh,loop
class Active(unittest.TestCase):
 def test_guards_and_lock(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db'; populate(db)
   with patch('active_updates.poll',return_value={'records':1}) as poll:
    self.assertEqual(refresh(db,'2099'),{'waiting_for_lock':True}); poll.assert_not_called()
    s=LifecycleStore(db); s.close('2099'); s.db.close()
    with open(str(db)+'.update.lock','a') as f:
     fcntl.flock(f,fcntl.LOCK_EX); self.assertEqual(refresh(db,'2099'),{'busy':True})
    self.assertEqual(refresh(db,'2099'),{'records':1}); self.assertTrue(poll.call_args.kwargs['partial'])
    with patch.object(LifecycleStore,'archived',return_value=True): self.assertEqual(refresh(db,'2099'),{'archived':True})
    self.assertEqual(poll.call_count,1)
 def test_retry(self):
  stop=threading.Event()
  with patch.object(stop,'wait',return_value=False),patch('active_updates.refresh',side_effect=[OSError('offline'),{'archived':True}]) as r:
   with self.assertLogs(level='ERROR'): loop('unused','2025',300,stop)
   self.assertEqual(r.call_count,2)
if __name__=='__main__': unittest.main()
