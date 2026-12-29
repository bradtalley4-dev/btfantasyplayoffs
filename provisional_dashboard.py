"""Commissioner-only preview; never replaces published standings."""
import json
from scoring import BASE
from reconciliation_store import ReviewStore
from provisional_standings import standings
from provisional import player_preview
from scoring import D

def dashboard(store, path, season):
    with store.tx():
        if not store.state(season)[2]:
            return dict(official=False,revealed=False,entries=[],games=0)
        entries=store.public(season)
        pool={p:(t,pos) for p,t,pos in store.db.execute('SELECT id,team,pos FROM player WHERE season=?',(season,))}
        games={g:(r,h,a) for g,r,h,a in store.db.execute('SELECT id,round,home,away FROM game WHERE season=?',(season,))}
        selected={p for e in entries for p in e['picks'].values()}
        from insurance import adjustments
        changes=adjustments(store,season)
        selected.update(c['target'] for team in changes.values() for pick in team.values()
                        for c in pick.values() if c['target'])
        expected=[(g,p) for g,(_,h,a) in games.items() for p in selected if pool[p][0] in (h,a)]
        all_keys=[(g,p) for g,(_,h,a) in games.items() for p in pool if pool[p][0] in (h,a)]
        # Use the same database transaction for a consistent view; no schema writes.
        review=ReviewStore.__new__(ReviewStore); review.db=store.db
        exists=store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_snapshot'").fetchone()
        rules=store.rules(season)
        fields=rules['QB']
        snapshots={}
        published={(g,p):json.loads(raw) for g,p,raw in store.db.execute('SELECT game,player,values_json FROM stat WHERE season=?',(season,))}
        for key in all_keys:
            if key in published:
                values={k:published[key].get(k) for k in fields}
                snapshots[key]=dict(values=values,sources=dict.fromkeys(fields,'published'),pending=[],disputes={},decisions={},revision=0)
        if exists:
            for g,p in all_keys:
                snap=review.get(season,g,p)
                if snap is not None:
                    if (g,p) in snapshots:
                        old=snapshots[g,p]['values']
                        for k in fields:
                            if snap['values'].get(k) is None:
                                snap['values'][k]=old[k]; snap['sources'][k]='retained'
                    snapshots[g,p]=snap
        leaders=player_leaders(pool,snapshots,rules)
        selected_snapshots={k:snapshots[k] for k in expected if k in snapshots}
        return dict(official=False,revealed=True,entries=standings(entries,pool,games,expected,selected_snapshots,rules,changes),leaders=leaders,games=len(games),expected=len(expected),available=len(selected_snapshots),schedule_verified=False)

def player_leaders(pool,snapshots,rules):
    totals={}
    for (_,p),snap in snapshots.items():
        team,pos=pool[p]
        score=player_preview(snap,pos,rules)
        row=totals.setdefault(p,dict(id=p,team=team,pos=pos,score=D(0),pending_count=0,records=0))
        row['score']+=D(score['points']); row['pending_count']+=int(not score['complete']); row['records']+=1
    rows=sorted(totals.values(),key=lambda x:(-x['score'],x['id']))
    for row in rows: row['score']=str(row['score'])
    return rows
