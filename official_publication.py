"""Explicit, revision-bound publication of reviewed final-game statistics."""
import json, hashlib, time
import stat_controls as controls
from scoring import BASE, D
from reconciliation_store import ReviewStore
from provisional import player_preview
from scoreboard import games

def _plan(store, season, game):
    if not store.state(season)[1] or store.archived(season):
        raise ValueError('Season must be locked and unarchived')
    match=next((g for g in games(store,season) if g['game']==game),None)
    if not match or match['status']!='final': raise ValueError('Final game required')
    review=ReviewStore.__new__(ReviewStore); review.db=store.db
    pool=dict(store.db.execute('SELECT id,pos FROM player WHERE season=? AND team IN (?,?)',(season,match['home'],match['away'])))
    from reliability import warnings
    alerts=[a for a in warnings(store.db,season) if a['game']==game]
    rows={}; blocked=[]
    for p in pool:
        snap=review.get(season,game,p)
        if not snap: continue
        result=player_preview(snap,pool[p],store.rules(season))
        missing_positive=controls.missing_observations(snap)
        if not result['complete'] or missing_positive:
            blocked.append(p)
            continue
        values={**snap['values'],**{k:v['value'] for k,v in snap['decisions'].items()}}
        if not set(values)<=set(store.rules(season)[pool[p]]): raise ValueError('Unknown statistic')
        values={k:v for k,v in values.items() if v is not None}
        if any(not D(v).is_finite() for v in values.values()): raise ValueError('Nonfinite statistic')
        rows[p]=dict(revision=snap['revision'],values={k:str(D(values[k])) for k in values})
    absent=sorted(set(pool)-set(rows)-set(blocked))
    old=dict(store.db.execute('SELECT player,values_json FROM stat WHERE season=? AND game=?',(season,game)))
    selected={}
    for raw, in store.db.execute("SELECT e.payload FROM entry e JOIN invite i USING(token_hash) WHERE i.season=?",(season,)):
        for pid in set(json.loads(raw)["picks"].values()):
            selected[pid]=selected.get(pid,0)+1
    absent_details=[dict(id=p,name=name,team=team,position=pos,entries_affected=selected.get(p,0),previously_published=p in old) for p,name,team,pos in store.db.execute("SELECT id,name,team,pos FROM player WHERE season=? ORDER BY team,name,id",(season,)) if p in absent]
    payload=dict(warnings=alerts,absent_details=absent_details,season=season,game=game,rows=rows,blocked=sorted(blocked),absent=absent,existing=old,scoreboard=match)
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    return payload,digest

def inspect(store,season,game):
    with store.tx():
        plan,digest=_plan(store,season,game)
        return dict(token=digest,warnings=plan['warnings'],ready=bool(plan['rows']) and not plan['blocked'] and not plan['warnings'],records=len(plan['rows']),blocked=plan['blocked'],absent=plan['absent'],absent_details=plan['absent_details'],selected_absent_count=sum(d['entries_affected']>0 for d in plan['absent_details']),coverage_verified=False)

def publish(store,season,game,token,*,confirmed=False,coverage_reviewed=False,reason=''):
    if confirmed is not True or coverage_reviewed is not True or not isinstance(reason,str) or not reason.strip() or len(reason)>1000:
        raise ValueError('Explicit confirmation, coverage review and reason required')
    with store.tx():
        plan,digest=_plan(store,season,game)
        if token!=digest: raise ValueError('Stale publication preview')
        if not plan['rows'] or plan['blocked'] or plan['warnings']: raise ValueError('Incomplete review')
        changed=0
        for p,row in plan['rows'].items():
            old=json.loads(plan['existing'].get(p,'{}'))
            values={**old,**row['values']}
            key=(season,game,p)
            active=controls.overrides(store.db,key)
            baseline=controls.read_row(store.db,key,True)
            # Only approved provider fields can become official restoration values.
            baseline.update({k:v for k,v in row['values'].items() if k not in active})
            controls.write_row(store.db,key,baseline,True)
            store.db.execute('UPDATE stat_override SET applied=1 WHERE season=? AND game=? AND player=?',key)
            if set(old)==set(values) and all(D(old[k])==D(v) for k,v in values.items()): continue
            store.db.execute('INSERT OR REPLACE INTO stat VALUES (?,?,?,?)',(season,game,p,json.dumps(values,sort_keys=True))); changed+=1
        store.db.execute('INSERT INTO audit VALUES (?,?,?)',(season,time.time(),json.dumps(dict(event='Reviewed game publication',game=game,token=token,changed=changed,reason=reason.strip(),absent=plan['absent']))))
        return dict(changed=changed,records=len(plan['rows']),coverage_verified=False)
