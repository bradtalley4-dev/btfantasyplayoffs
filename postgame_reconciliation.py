"""Stage supplemental rows for reported games without publishing official scores."""
from contextlib import closing
import json
from lifecycle import LifecycleStore
from reconciliation_store import ReviewStore
from scoreboard import games
from scoring import BASE
from hybrid_preview import preview
from identity import canonical
from provider_diagnostic import number

def reconcile(path, season, rows):
    season=str(season)
    with closing(ReviewStore(path)) as r, r.db:
        r.db.execute('BEGIN IMMEDIATE')
        s=LifecycleStore.__new__(LifecycleStore); s.db=r.db
        if not s.state(season)[1] or s.archived(season): raise ValueError('Season must be locked and unarchived')
        eligible={g['game'] for g in games(s,season) if g['status'] in ('reported','final')}
        aliases={ '_'.join(g.split('_')[:2]+[canonical(t) for t in g.split('_')[2:]]):g for g in eligible }
        if len(aliases)!=len(eligible): raise ValueError('Ambiguous game aliases')
        pool=dict(r.db.execute('SELECT id,team FROM player WHERE season=?',(season,)))
        changed=matched=0
        for (game,p), row in rows.items():
            game=aliases.get(game,game)
            if game not in eligible or p not in pool: continue
            teams=r.db.execute('SELECT home,away FROM game WHERE season=? AND id=?',(season,game)).fetchone()
            if canonical(row['team'])!=canonical(pool[p]) or canonical(pool[p]) not in map(canonical,teams): raise ValueError('Supplement team mismatch')
            supplemental={k:number(row[k]) for k in BASE}
            old=r.get(season,game,p)
            live={}
            if old:
                live={k:v for k,v in old['values'].items() if old['sources'][k]=='live'}
                live.update({k:v['live'] for k,v in old['disputes'].items()})
            result=preview(live,supplemental,old['values'] if old else None)
            matched+=1
            if old and all(old[k]==v for k,v in result.items()): continue
            r.db.execute('INSERT INTO review_snapshot VALUES (?,?,?,?,?) ON CONFLICT(season,game,player) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',(season,game,p,old['revision']+1 if old else 1,json.dumps(result,sort_keys=True)))
            changed+=1
        return dict(matched=matched,changed=changed,official=False,coverage_verified=False)

def fetch_and_reconcile(path, season, provider=None):
    """Fetch one bounded CSV snapshot; never publish official statistics."""
    import tempfile
    from pathlib import Path
    from updates import HTTPSProvider
    from provider_diagnostic import reference
    season=str(season)
    if len(season)!=4 or not season.isascii() or not season.isdigit():
        raise ValueError('Invalid season')
    provider=provider or HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{season}.csv')
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/'stats.csv'
        provider.fetch(file)
        raw=reference(file,season)
        rows={}
        for (game,player),row in raw.items():
            parts=game.split('_')
            if len(parts)!=4 or parts[0]!=season or parts[1] not in ('19','20','21','22'):
                raise ValueError('Invalid postseason game ID')
            key=('_'.join(parts[:2]+[canonical(t) for t in parts[2:]]),player)
            if key in rows: raise ValueError('Duplicate canonical reference row')
            rows[key]=row
        return reconcile(path,season,rows)
