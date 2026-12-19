import tempfile,time,unittest
from pathlib import Path
from lifecycle import LifecycleStore
from milestone_backup import run
class MilestoneTests(unittest.TestCase):
    def test_retry_and_dedup(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'db'; s=LifecycleStore(p)
            s.db.executemany('INSERT INTO season(id,deadline) VALUES (?,?)',[('2025',time.time()-10),('2099',time.time()-10),('2026',time.time()+10000)])
            calls=[]
            def upload(*a,**kw):
                calls.append(kw)
                if len(calls)==1: raise IOError('test')
                return 'verified-key'
            run(p,None,'test',upload); run(p,None,'test',upload); run(p,None,'test',upload)
            self.assertEqual(len(calls),2)
            self.assertEqual(s.db.execute('SELECT * FROM backup_milestone').fetchall(),[('2025','deadline','verified-key')]); s.db.close()
