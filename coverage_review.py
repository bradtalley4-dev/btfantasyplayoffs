"""Read-only coverage review; missing records are not evidence of zero points."""
import json
from scoreboard import games

def coverage(store, season):
    store.state(season)
    selected = {}
    for payload, in store.db.execute('SELECT e.payload FROM entry e JOIN invite i USING(token_hash) WHERE i.season=?',(season,)):
        for player in set(json.loads(payload)['picks'].values()):
            selected[player] = selected.get(player,0)+1
    results=[]
    for game in games(store,season):
        if game['status'] not in ('reported','final'):
            continue
        missing=[]
        for pid,name,team,pos in store.db.execute('SELECT id,name,team,pos FROM player WHERE season=? AND team IN (?,?) AND NOT EXISTS (SELECT 1 FROM stat WHERE stat.season=player.season AND stat.player=player.id AND stat.game=?) ORDER BY team,name,id',(season,game['home'],game['away'],game['game'])):
            missing.append(dict(id=pid,name=name,team=team,position=pos,entries_affected=selected.get(pid,0)))
        results.append(dict(game=game['game'],round=game['round'],status=game['status'],missing_count=len(missing),selected_missing_count=sum(p['entries_affected']>0 for p in missing),missing=missing))
    return dict(games=results,missing_count=sum(g['missing_count'] for g in results),selected_missing_count=sum(g['selected_missing_count'] for g in results),provider_verified=False)
