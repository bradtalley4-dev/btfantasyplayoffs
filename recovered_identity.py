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

def review_candidates(report):
    """Only unambiguous flagged pairs not claimed by standard suggestions."""
    from collections import Counter
    rows=report.get('position_review',[])+report.get('season_game_report',{}).get('position_review',[])
    pairs={(r['provider_id'],r['reference_id']):r for r in rows}
    pc=Counter(p for p,r in pairs); rc=Counter(r for p,r in pairs)
    standard=report['suggestions']
    return [v for (p,r),v in pairs.items() if pc[p]==rc[r]==1 and v.get('requires_individual_review') is True and {v.get('position'),v.get('provider_position')}=={'DL','LB'} and not any(x['provider_id']==p or x['reference_id']==r for x in standard)]

def approve_position(jobs,drafts,path,job_id,confirmed,provider_id,reference_id):
    if confirmed is not True or not all(isinstance(x,str) for x in (job_id,provider_id,reference_id)):
        raise ValueError('Explicit individual approval required')
    job=jobs.status(job_id)
    if not job or job['state']!='complete' or not job.get('result'):
        raise ValueError('Completed diagnostic unavailable')
    report=job['result']
    matches=[r for r in review_candidates(report) if r['provider_id']==provider_id and r['reference_id']==reference_id]
    if len(matches)!=1: raise ValueError('Unambiguous flagged identity unavailable')
    return drafts.with_current(report['draft_token'],lambda: approve_bulk(path,matches,True))

def approve_manual(jobs,drafts,path,job_id,confirmed,provider_id,reference_id):
    """Explicit alternate-name resolution using observed postseason evidence only."""
    if confirmed is not True or not all(isinstance(x,str) for x in (job_id,provider_id,reference_id)):
        raise ValueError('Explicit manual approval required')
    job=jobs.status(job_id)
    if not job or job['state']!='complete' or not job.get('result'):
        raise ValueError('Completed diagnostic unavailable')
    report=job['result']
    if any(r['provider_id']==provider_id or r['reference_id']==reference_id for r in report['suggestions']):
        raise ValueError('Identity already suggested')
    observed=[r for r in report.get('season_game_report',{}).get('manual_observations',[]) if r['provider_id']==provider_id]
    refs=[r for r in report['uncovered_pool'] if r['id']==reference_id]
    if len(observed)!=1 or len(refs)!=1:
        raise ValueError('Observed provider player and unmatched reference required')
    from identity import canonical
    a,b=observed[0],refs[0]
    if canonical(a['team'])!=canonical(b['team']) or not (a['provider_position']==b['pos'] or {a['provider_position'],b['pos']}=={'DL','LB'}):
        raise ValueError('Incompatible team or position')
    return drafts.with_current(report['draft_token'],lambda: approve_bulk(path,[dict(provider_id=provider_id,reference_id=reference_id,provider_position=a['provider_position'],position=b['pos'])],True))
