import threading
import time
import unittest
from diagnostic_jobs import DiagnosticJobs

class JobTests(unittest.TestCase):
    def wait(self, jobs, state):
        end=time.monotonic()+2
        while time.monotonic()<end:
            result=jobs.status()
            if result['state']==state: return result
            time.sleep(.005)
        self.fail(str(jobs.status()))

    def test_result_recovery(self):
        jobs=DiagnosticJobs()
        key=jobs.start(lambda progress: (progress(done=1), {'matches':9})[1])
        self.wait(jobs,'complete')
        self.assertEqual(jobs.status(key)['result'],{'matches':9})
        self.assertEqual(jobs.status()['progress'],{'done':1})
        self.assertIsNone(jobs.status('wrong'))

    def test_cancel_and_exclusion(self):
        jobs=DiagnosticJobs(); gate=threading.Event()
        def work(progress):
            gate.wait(2); progress(done=1)
        key=jobs.start(work)
        try:
            with self.assertRaises(ValueError): jobs.start(work)
            self.assertEqual(jobs.cancel(key),'cancelling')
            with self.assertRaises(ValueError): jobs.start(work)
        finally: gate.set()
        self.wait(jobs,'cancelled')
        jobs.start(lambda progress: 42)
        self.assertEqual(self.wait(jobs,'complete')['result'],42)

    def test_failure(self):
        jobs=DiagnosticJobs()
        def fail(progress): raise RuntimeError('synthetic')
        with self.assertLogs(level='ERROR'):
            jobs.start(fail); self.wait(jobs,'failed')
        self.assertIsNone(jobs.status()['result'])
