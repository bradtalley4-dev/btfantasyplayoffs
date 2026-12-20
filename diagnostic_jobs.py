"""Single-worker, in-process diagnostic lifecycle; no competition writes."""
import copy
import logging
import secrets
import threading
import time

class Cancelled(Exception):
    pass

class DiagnosticJobs:
    def __init__(self):
        self._lock = threading.Lock()
        self._job = None

    def start(self, work):
        with self._lock:
            if self._job and self._job['state'] in ('running', 'cancelling'):
                raise ValueError('Diagnostic already running')
            job = dict(id=secrets.token_urlsafe(24), state='running', started=time.time(), progress={}, result=None)
            self._job = job
            def progress(**fields):
                with self._lock:
                    if job['state'] == 'cancelling':
                        raise Cancelled()
                    job['progress'].update(fields)
            def run():
                try:
                    result = work(progress)
                    with self._lock:
                        if job['state'] == 'cancelling':
                            job['state'] = 'cancelled'
                        else:
                            job.update(state='complete', result=result)
                except Cancelled:
                    with self._lock:
                        job['state'] = 'cancelled'
                except Exception:
                    logging.exception('Diagnostic job failed')
                    with self._lock:
                        job.update(state='failed', error='Diagnostic failed; check server logs')
                finally:
                    with self._lock:
                        job['finished'] = time.time()
            threading.Thread(target=run, daemon=True).start()
            return job['id']

    def status(self, job_id=None):
        with self._lock:
            if not self._job or (job_id is not None and self._job['id'] != job_id):
                return None
            return copy.deepcopy(self._job)

    def cancel(self, job_id):
        with self._lock:
            if not self._job or self._job['id'] != job_id:
                raise ValueError('Unknown diagnostic job')
            if self._job['state'] == 'running':
                self._job['state'] = 'cancelling'
            return self._job['state']
