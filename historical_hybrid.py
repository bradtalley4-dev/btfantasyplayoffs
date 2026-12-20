"""Disposable historical replay, not an independent provider verification."""
from decimal import Decimal as D
from nflverse import schedule
from scoreboard import games
from postgame_reconciliation import fetch_and_reconcile
from updates import FileProvider
from provisional_dashboard import dashboard
from official_publication import inspect,publish
from reconciliation_store import ReviewStore
from contextlib import closing

def exercise(s,path,y,sp,pp):
    schedule(s,y,sp,trust_results=True)
    before=s.standings(y)
    first=fetch_and_reconcile(path,y,FileProvider(pp))
    repeat=fetch_and_reconcile(path,y,FileProvider(pp))
    if not first['matched'] or repeat['changed'] or s.standings(y)!=before:
        raise ValueError('Historical staging isolation failed')
    preview=dashboard(s,path,y)
    count=0
    for g in games(s,y):
        plan=inspect(s,y,g['game'])
        if not plan['ready']: raise ValueError('Historical publication blocked')
        result=publish(s,y,g['game'],plan['token'],confirmed=True,coverage_reviewed=True,reason='Disposable historical test only; not independent coverage verification')
        count+=result['changed']
    if count!=first['matched']: raise ValueError('Publication count mismatch')
    actual={e['name']:e for e in s.standings(y)}
    for e in preview['entries']:
        a=actual[e['name']]
        if any(D(str(a[k]))!=D(e[k]) for k in ('total','bonus')) or any(D(str(a['rounds'][k]))!=D(v) for k,v in e['rounds'].items()): raise ValueError('Preview publication mismatch')
        if sum(D(p['total']) for p in e['players'])!=D(e['total']): raise ValueError('Roster sum mismatch')
    return dict(staged=first['matched'],published=count,repeat_changes=repeat['changed'],entries=len(actual),leaders=len(preview['leaders']),preview_matches=True,provider_accuracy_verified=False)
