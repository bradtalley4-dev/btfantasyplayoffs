"""Explicit, revision-bound publication of reviewed final-game statistics."""
import json, hashlib, time
import stat_controls as controls
from scoring import D
from backend import conf
from insurance import adjustments
from reconciliation_store import ReviewStore
from provisional import player_preview
from scoreboard import games

def _affected(store, season, match, teams):
    """Mirror the effective picks used by the scoring engine for this game."""
    changes = adjustments(store, season)
    affected = {}
    for name, raw in store.db.execute(
            'SELECT i.name,e.payload FROM entry e JOIN invite i USING(token_hash) '
            'WHERE i.season=? ORDER BY i.name', (season,)):
        entry = json.loads(raw)
        for slot, original in entry['picks'].items():
            change = changes.get(name, {}).get(original, {}).get(match['round'], {})
            if change.get('credit') is not None:
                continue
            pid = change.get('target', original)
            if pid not in teams:
                continue
            team = teams[pid]
            power = slot.split('-')[0] in ('AFC','NFC')
            bonus = match['round']=='SB' and entry['pred'].get(conf(team))==team
            affected.setdefault(pid, []).append(dict(name=name, power=power, bonus=bonus))
    return affected


def _impact(entries, dispute, weight):
    """Point change if the independent count replaces the live count."""
    base = (D(dispute['supplement'])-D(dispute['live']))*D(str(weight))
    for entry in entries:
        weekly = base*(D('1.25') if entry['power'] else 1)
        overall = weekly*(D('1.25') if entry['bonus'] else 1)
        yield dict(entry, weekly=str(weekly), overall=str(overall))


def _plan(store, season, game):
    if not store.state(season)[1] or store.archived(season):
        raise ValueError('Season must be locked and unarchived')
    match=next((g for g in games(store,season) if g['game']==game),None)
    if not match or match['status']!='final': raise ValueError('Final game required')
    review=ReviewStore.__new__(ReviewStore); review.db=store.db
    players = {pid:(name,team,pos) for pid,name,team,pos in store.db.execute(
        'SELECT id,name,team,pos FROM player WHERE season=? AND team IN (?,?) ORDER BY team,name,id',
        (season,match['home'],match['away']))}
    affected = _affected(store,season,match,{pid:t for pid,(_,t,_) in players.items()})
    rules = store.rules(season)
    checks = []
    from reliability import warnings
    alerts=[a for a in warnings(store.db,season) if a['game']==game]
    rows={}; blocked=[]
    for p,(name,team,pos) in players.items():
        snap=review.get(season,game,p)
        if not snap: continue
        result=player_preview(snap,pos,rules)
        missing_positive=controls.missing_observations(snap)
        if not result['complete'] or missing_positive:
            blocked.append(p)
            entries = affected.get(p, [])
            disputes = []
            for field in result['unresolved']:
                pair = snap['disputes'][field]
                disputes.append(dict(field=field, live=pair['live'], independent=pair['supplement'],
                    impacts=list(_impact(entries, pair, rules[pos][field]))))
            pending = sorted((set(result['pending']) | set(missing_positive))-set(result['unresolved']))
            checks.append(dict(player=p,name=name,team=team,entries=entries,
                               pending=pending,disputes=disputes))
            continue
        values={**snap['values'],**{k:v['value'] for k,v in snap['decisions'].items()}}
        if not set(values)<=set(rules[pos]): raise ValueError('Unknown statistic')
        values={k:v for k,v in values.items() if v is not None}
        if any(not D(v).is_finite() for v in values.values()): raise ValueError('Nonfinite statistic')
        rows[p]=dict(revision=snap['revision'],values={k:str(D(values[k])) for k in values})
    absent=sorted(set(players)-set(rows)-set(blocked))
    old=dict(store.db.execute('SELECT player,values_json FROM stat WHERE season=? AND game=?',(season,game)))
    absent_details = [dict(id=p,name=name,team=team,position=pos,
        entries_affected=len(affected.get(p,[])), entries=affected.get(p,[]),
        previously_published=p in old) for p,(name,team,pos) in players.items() if p in absent]
    payload=dict(checks=checks,warnings=alerts,absent_details=absent_details,season=season,game=game,rows=rows,blocked=sorted(blocked),absent=absent,existing=old,scoreboard=match)
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    return payload,digest

def inspect(store,season,game):
    with store.tx():
        plan,digest=_plan(store,season,game)
        return dict(token=digest,checks=plan["checks"],warnings=plan['warnings'],ready=bool(plan['rows']) and not plan['blocked'] and not plan['warnings'],records=len(plan['rows']),blocked=plan['blocked'],absent=plan['absent'],absent_details=plan['absent_details'],selected_absent_count=sum(d['entries_affected']>0 for d in plan['absent_details']),coverage_verified=False)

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
