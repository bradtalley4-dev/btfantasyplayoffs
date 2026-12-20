"""Exercise actual live-provider refresh against a disposable historical competition."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from bdl_adapter import Client
from lifecycle import LifecycleStore
from provider_diagnostic import reference
from provider_workflow import suggestions
from reconciliation_store import ReviewStore
from live_reconciliation import refresh
from cloud_replay import POS
from identity import canonical

def run(year, game, source, *, client=None, reviewed=None):
    y=str(year)
    parts=game.split('_')
    if len(parts)!=4 or parts[0]!=y: raise ValueError('Invalid game')
    with TemporaryDirectory() as tmp:
        csv=Path(tmp)/'stats.csv'; source.fetch(csv)
        ref={k:v for k,v in reference(csv,year).items() if k[0]==game}
        if not ref: raise ValueError('Reference game not found')
        players=[dict(id=p,name=r.get('player_display_name') or p,team=canonical(r['team']),pos=POS[r['position']]) for (_,p),r in ref.items() if r['position'] in POS]
        client=client or Client()
        external=client.find_game(game); rows=client.game_stats(external)
        eligible={(game,p['id']):ref[(game,p['id'])] for p in players}
        proposed=suggestions(rows,eligible,{})
        suggested_ids={r['provider_id'] for r in proposed}
        excluded=[]
        for row in rows:
            if str(row['player_id']) in suggested_ids: continue
            candidates=suggestions([row],ref,{})
            details=[dict(reference_id=c['reference_id'],position=ref[(game,c['reference_id'])]['position']) for c in candidates]
            excluded.append(dict(provider_id=str(row['player_id']),name=row.get('player_name'),team=row['team'],position=row.get('position'),reference_candidates=details,reason='Outside eligible reference positions' if details and all(d['position'] not in POS for d in details) else 'Needs identity review'))
        allowed={(r['provider_id'],r['reference_id']) for r in proposed}
        reviewed=reviewed or {}
        if any((k,v) not in allowed for k,v in reviewed.items()): raise ValueError('Mapping not supported by unique historical name/team match')
        # A cached response makes repeat testing deterministic and avoids extra API calls.
        class Snapshot:
            def find_game(self,g): return external
            def game_stats(self,g): return rows
        path=Path(tmp)/'test.db'
        with closing(LifecycleStore(path).db) as db:
            s=LifecycleStore.__new__(LifecycleStore); s.db=db
            # Use normal competition creation with all historical playoff teams and pool.
            allref=reference(csv,year); pool={}
            for (_,p),r in allref.items():
                if r['position'] in POS: pool[p]=dict(id=p,name=r.get('player_display_name') or p,team=canonical(r['team']),pos=POS[r['position']])
            s.new_season(y,time.time()+3600,sorted({p['team'] for p in pool.values()}),list(pool.values()))
            s.close(y); s.reveal(y)
            p=players[0]['id']; s.record(y,game,'WC' if parts[1]=='19' else {'20':'DIV','21':'CONF','22':'SB'}[parts[1]],canonical(parts[3]),canonical(parts[2]),p,{})
            before=list(db.execute('SELECT * FROM stat'))
            with closing(ReviewStore(path)) as store:
                for k,v in reviewed.items(): store.approve_mapping('bdl',k,v,confirmed=True)
            first=refresh(path,y,game,client=Snapshot()); repeat=refresh(path,y,game,client=Snapshot())
            if repeat['changed'] or list(db.execute('SELECT * FROM stat'))!=before: raise ValueError('Isolation or repeat check failed')
            return dict(first=first,repeat_changes=repeat['changed'],mapping_suggestions=proposed,unmatched_identity_details=excluded,official_database_changed=False,provider_accuracy_verified=False,matched_test_exercised=bool(first['matched']))
