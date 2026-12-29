"""Schedule CSV adapter. Only publish scores for games with a non-tied result.
The schedule feed does not independently establish live status or finality.
Explicit --trust-results is required to treat populated results as final.
"""
import argparse,csv,json,tempfile
from pathlib import Path
from identity import resolve
from scoreboard import save
from updates import HTTPSProvider,FileProvider,poll
from lifecycle import LifecycleStore

ROUNDS={'WC':19,'DIV':20,'CON':21,'SB':22}

def schedule(store,season,path,*,trust_results=False, report_results=False):
    eligible={r[0] for r in store.db.execute('SELECT code FROM team WHERE season=?',(season,))}
    store.state(season)
    if store.archived(season): return {'archived':True}
    snapshots=[]; seen=set()
    with open(path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        required={'season','game_type','week','away_team','home_team','away_score','home_score','game_id','result'}
        if not required<=set(reader.fieldnames or []): raise ValueError('Schedule schema mismatch')
        for row in reader:
            if row['season']!=season or row['game_type'] not in ROUNDS: continue
            r=row['game_type']; w=ROUNDS[r]
            if int(row['week'])!=w: raise ValueError('Unexpected playoff week')
            a,h=(resolve(row[k],eligible) for k in ('away_team','home_team'))
            if row['game_id'].split('_')[:2]!=[season,str(w)]: raise ValueError('Game ID mismatch')
            g=f'{season}_{w}_{a}_{h}'
            if g in seen: raise ValueError('Duplicate schedule game')
            seen.add(g)
            d=dict(game=g,round='CONF' if r=='CON' else r,home=h,away=a,status='scheduled')
            if (trust_results or report_results) and row['result'].strip():
                hs,aws=(int(row[k]) for k in ('home_score','away_score'))
                if hs-aws!=int(row['result']) or hs==aws or min(hs,aws)<0: raise ValueError('Invalid result')
                d.update(status='final' if trust_results else 'reported',home_score=hs,away_score=aws)
            if row.get('gameday') and row.get('gametime'):
                from datetime import datetime
                from zoneinfo import ZoneInfo
                try:
                    local=datetime.strptime(row['gameday']+' '+row['gametime'],'%Y-%m-%d %H:%M')
                    d['kickoff']=int(local.replace(tzinfo=ZoneInfo('America/New_York')).timestamp())
                except ValueError:
                    pass
            snapshots.append(d)
    if not snapshots: raise ValueError('No postseason schedule rows')
    # Do not downgrade an existing live/final game with a schedule-only snapshot.
    from scoreboard import games
    applied=0
    with store.tx():
        existing={g['game']:g for g in games(store,season)}
        for d in snapshots:
            old=existing.get(d['game'],{})
            if d['status']=='scheduled' and old.get('status') in ('live','halftime','final','postponed','reported'): continue
            if d['status']=='reported' and old.get('status')=='final': continue
            if d.get('kickoff') and d['status']=='scheduled':
                store.db.execute("INSERT OR IGNORE INTO kickoff VALUES (?,?,?,?)",
                                 (season,d['game'],d['kickoff'],'schedule'))
            if all(old.get(k)==d.get(k) for k in ('game','round','home','away','status','home_score','away_score')): continue
            save(store,season,d,in_transaction=True); applied+=1
    return {'schedule_rows':len(snapshots),'applied':applied,'trusted_results':trust_results}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('database');p.add_argument('season');p.add_argument('kind',choices=['schedule','stats']);p.add_argument('source');p.add_argument('--trust-results',action='store_true');a=p.parse_args()
    provider=HTTPSProvider(a.source) if a.source.startswith('https://') else FileProvider(a.source)
    s=LifecycleStore(a.database)
    try:
        if a.kind=='stats': result=poll(s,a.season,provider,partial=True)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/'schedule.csv';provider.fetch(path);result=schedule(s,a.season,path,trust_results=a.trust_results)
        print(json.dumps(result))
    finally:s.db.close()
