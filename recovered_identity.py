"""Approve only a completed, current, server-generated diagnostic report."""
from registry_workflow import approve_bulk

def approve_recovered(jobs, drafts, path, job_id, confirmed):
    if confirmed is not True or not isinstance(job_id, str):
        raise ValueError('Explicit approval and diagnostic ID required')
    job = jobs.status(job_id)
    if not job or job['state'] != 'complete' or not job.get('result'):
        raise ValueError('Completed diagnostic unavailable')
    report = job['result']
    return drafts.with_current(report['draft_token'], lambda: approve_bulk(path, report['suggestions'], confirmed))
