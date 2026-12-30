"""Read-only historical replay in a disposable in-memory database."""
import csv, tempfile, random, time, math
from pathlib import Path
from decimal import Decimal as D
from collections import Counter
from backend import OFF, DEF, conf
from identity import canonical
from lifecycle import LifecycleStore
from maintenance import inspect_coverage
from updates import FileProvider
from ingest import ingest
from stat_controls import recovery, RECOVERY
from nflverse import schedule
from integrity import review
from scoring import BASE, ROUNDS
POS={**{p:p for p in OFF},**{p:'DL' for p in ('DE','DT','NT','DL')},**{p:'LB' for p in ('LB','OLB','MLB','ILB')},**{p:'DB' for p in ('CB','FS','SS','S','SAF','DB')}}

def replay(schedule_provider, stats_provider, year, *, exercise_refresh=False, exercise_hybrid=False, commissioner=False, injuries=False):
    if injuries and not commissioner: raise ValueError("Practice mode required")
    from playoff_practice import prepare, arrange, verify
    y=str(year)
    with tempfile.TemporaryDirectory() as tmp:
        sp,pp=Path(tmp)/'schedule.csv',Path(tmp)/'stats.csv'
        schedule_provider.fetch(sp); stats_provider.fetch(pp)
        a=inspect_coverage(FileProvider(sp),'schedule',year); b=inspect_coverage(FileProvider(pp),'stats',year)
        if any(not x.get('schema_ok') or not x.get('full_playoff_shape') or x['duplicate_rows'] or x['invalid_rows'] for x in (a,b)) or a['game_ids']!=b['game_ids'] or a['rows'].get('consistent_score_rows')!=13 or any(v['blank'] or v['invalid'] for v in b['stat_fields'].values()): raise ValueError('Historical feed reconciliation failed')
        with pp.open() as f: rows=[r for r in csv.DictReader(f) if r['season']==y and r['season_type']=='POST']
        teams=sorted({t for g in a['game_ids'] for t in g.split('_')[2:]}); pool={}; conflicts=set()
        for r in rows:
            p=r['player_id']; pos=POS.get(r['position']); t=canonical(r['team'])
            if not pos: continue
            item=dict(id=p,name=r.get('player_display_name') or p,team=t,pos=pos)
            if p in pool and (pool[p]['team'],pool[p]['pos'])!=(t,pos): conflicts.add(p)
            pool[p]=item
        for p in conflicts: pool.pop(p,None)
        players=sorted(pool.values(),key=lambda p:p['id']); rng=random.Random(42)
        store_type=LifecycleStore
        if commissioner:
            from commissioner_rehearsal import PracticeStore
            if y!='2025' or exercise_refresh or exercise_hybrid:
                raise ValueError('Expected 2025 practice replay')
            store_type=PracticeStore
            finalists={conf(canonical(r['team'])):canonical(r['team']) for r in rows if r['week']=='22'}
        plan=prepare(players,rows,pp) if injuries else None
        tokens=[]
        s=store_type(str(Path(tmp)/'replay.db') if exercise_refresh or exercise_hybrid else ':memory:')
        try:
            s.new_season(y,time.time()+3600,teams,players); entries=[]
            for i in range(12):
                quotas=[p for p,n in OFF.items() for _ in range(n)]; rng.shuffle(quotas); picks={}
                for t,pos in zip(teams,quotas):
                    for side,group in [('O',{pos}),('D',DEF)]: picks[t+'-'+side]=rng.choice([p['id'] for p in players if p['team']==t and p['pos'] in group])
                for c in ('AFC','NFC'):
                    for side,group in [('O',OFF),('D',DEF)]: picks[c+'-'+side]=rng.choice([p['id'] for p in players if conf(p['team'])==c and p['pos'] in group and p['id'] not in picks.values()])
                pred={c:rng.choice([t for t in teams if conf(t)==c]) for c in ('AFC','NFC')}
                if commissioner and i==0: pred=finalists.copy()
                if plan: arrange(plan,i,picks,players)
                name=f'Replay {i+1:02}'
                tokens.append(s.invite(y,name))
                s.submit(tokens[-1],picks,pred)
                entries.append((name,picks,pred))
            if commissioner:
                from commissioner_rehearsal import stages
                snapshots=stages(s,y,sp,rows,Path(tmp),plan,tokens)
                if plan:
                    entries[2][1][plan['wc']['team']+'-D']=plan['swap']['id']
            else:
                s.close(y); s.reveal(y)
            refresh_check=None; hybrid_check=None
            if exercise_refresh:
                from active_updates import refresh, refresh_schedule
                from coverage_review import coverage
                db=str(Path(tmp)/'replay.db')
                refresh_schedule(db,y,FileProvider(sp))
                before=coverage(s,y)
                report=refresh(db,y,FileProvider(pp))
                after=coverage(s,y)
                first_refresh=s.standings(y)
                repeated=refresh(db,y,FileProvider(pp))
                if first_refresh!=s.standings(y) or repeated['changes']['unchanged']!=report['records'] or repeated['changes']['new'] or repeated['changes']['corrected'] or not before['selected_missing_count'] or after['missing_count']>=before['missing_count']:
                    raise ValueError('Active refresh regression failed')
                refresh_check=dict(before=before['missing_count'],after=after['missing_count'],selected_before=before['selected_missing_count'],selected_after=after['selected_missing_count'],repeat_changes=repeated['changes'],isolated=True)
            elif exercise_hybrid:
                from historical_hybrid import exercise
                hybrid_check=exercise(s,str(Path(tmp)/'replay.db'),y,sp,pp)
                hybrid_standings=s.standings(y)
                report=ingest(s,y,pp)
                if hybrid_standings!=s.standings(y): raise ValueError('Hybrid publication differs from direct import')
            else: report=ingest(s,y,pp)
            schedule(s,y,sp,trust_results=True); first=s.standings(y)
            ingest(s,y,pp); schedule(s,y,sp,trust_results=True)
            if first!=s.standings(y): raise ValueError('Repeated import changed standings')
            rules=s.rules(y); expected={n:[D(0)]*5 for n,_,_ in entries}
            for r in rows:
                p=r['player_id']; info=pool.get(p)
                if not info or info['team']!=canonical(r['team']): continue
                recovered=recovery(r)
                if recovered is None: raise ValueError('Missing recovery data')
                idx=int(r['week'])-19; base=sum(D(str(recovered) if k==RECOVERY else r[k])*D(str(v)) for k,v in rules[info['pos']].items())
                for n,picks,pred in entries:
                    effective=picks
                    if plan and idx==1 and n in ('Replay 01','Replay 02'):
                        effective=dict(picks)
                        effective[plan['div']['team']+'-D']=None if n=='Replay 01' else plan['sub']['id']
                    slot=next((k for k,v in effective.items() if v==p),None)
                    if slot is None: continue
                    points=base*(D('1.25') if slot[:3] in ('AFC','NFC') else 1); expected[n][idx]+=points
                    if idx==3 and pred[conf(info['team'])]==info['team']: expected[n][4]+=points*D('.25')
            if plan:
                expected['Replay 01'][1]+=plan['credit']
            for x in first:
                e=expected[x['name']]
                if [D(str(x['rounds'][r])) for r in ROUNDS]+[D(str(x['bonus'])),D(str(x['total']))]!=e+[sum(e)]: raise ValueError('Reference score mismatch')
            check=review(s,y)
            if not check['ready']: raise ValueError('Bracket reconciliation failed: '+str(check['errors']))
            if commissioner:
                if snapshots[-1]['standings']!=first: raise ValueError('Round publication mismatch')
                s.archive_season(y,True)
                from coverage_review import coverage
                verify(snapshots,expected,ROUNDS)
                result=dict(stages=snapshots,coverage=coverage(s,y),players=len(players))
                if plan:
                    result['practice']=dict(scratch=plan['wc']['name'],swap=plan['swap']['name'],
                        original=plan['div']['name'],sub=plan['sub']['name'],
                        average=plan['div']['reference_ppg'],credit=str(plan['credit']))
                return result
            return dict(year=year,matched_games=13,entries=len(entries),eligible_players=len(players),excluded_conflicting_players=len(conflicts),import_report=report,repeat_import_unchanged=True,reference_scores_match=True,bracket_check=check,standings=first,official_database_changed=False,provider_accuracy_verified=False,active_refresh_check=refresh_check,hybrid_check=hybrid_check if exercise_hybrid else None)
        finally: s.db.close()
