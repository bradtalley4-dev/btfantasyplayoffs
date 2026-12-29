"""Fetch one scheduled game into the isolated review workspace, never official scores."""
from contextlib import closing
from bdl_adapter import Client
from lifecycle import LifecycleStore
from reconciliation_store import ReviewStore
from provider_identity import translate
from provider_workflow import suggestions
from identity import canonical
from hybrid_preview import evidence

def refresh(path, season, game, *, client=None):
    season=str(season)
    def context(s):
        if not s.state(season)[1] or s.archived(season):
            raise ValueError('Season must be locked and unarchived')
        row=s.db.execute('SELECT home,away FROM game WHERE season=? AND id=?',(season,game)).fetchone()
        if not row: raise ValueError('Unknown scheduled game')
        parts=game.split('_')
        if len(parts)!=4 or parts[0]!=season or tuple(map(canonical,parts[2:]))!=tuple(map(canonical,row[::-1])):
            raise ValueError('Game ID does not match scheduled teams')
        return {(game,p):dict(team=t,player_display_name=n) for p,t,n in s.db.execute('SELECT id,team,name FROM player WHERE season=?',(season,)) if t in row}
    with closing(LifecycleStore(path).db) as db:
        s=LifecycleStore.__new__(LifecycleStore); s.db=db
        ref=context(s)
    client=client or Client(); external=client.find_game(game); rows=client.game_stats(external)
    with closing(ReviewStore(path)) as review:
        with review.db:
            review.db.execute('BEGIN IMMEDIATE')
            s=LifecycleStore.__new__(LifecycleStore); s.db=review.db
            if context(s)!=ref: raise ValueError('Pool changed during retrieval')
            mapping=review.mapping('bdl')
            accepted,unresolved=translate(rows,mapping,{external:game},ref)
            if len({r["player_id"] for r in accepted})!=len(accepted): raise ValueError("Duplicate player-game")
            from reliability import capture
            capture(review.db,season,game,rows,mapping,ref)
            fields=s.rules(season)["QB"]
            changed=0
            for r in accepted:
                p=r['player_id']; old=review.get(season,game,p,raw=True)
                # Retain independently observed evidence, but accept fresh live corrections.
                supplemental={}
                live={}
                if old:
                    supplemental={k:v for k,v in old['values'].items() if old['sources'][k]=='supplement'}
                    supplemental.update(old.get('agreed',{}))
                    supplemental.update({k:v['supplement'] for k,v in old['disputes'].items()})
                    live={k:v for k,v in old['values'].items() if old['sources'][k]=='live'}
                    live.update({k:v['live'] for k,v in old['disputes'].items()})
                live.update({k:v for k,v in r['stats'].items() if k in fields})
                from scoring import FORCED
                if FORCED in fields:
                    live[FORCED]=None
                result=evidence(live,supplemental,old,r.get('candidate_components',{}))
                changed+=review.save_snapshot((season,game,p),old,result)
            return dict(official=False,game=game,provider_game=external,received=len(rows),matched=len(accepted),changed=changed,unresolved=unresolved,mapping_suggestions=suggestions(rows,ref,mapping),coverage_verified=False)
