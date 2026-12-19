"""Explicit, reviewed cross-provider IDs; no fuzzy name matching."""
from identity import canonical

def translate(rows, player_map, game_map, reference):
    if len(set(player_map.values())) != len(player_map):
        raise ValueError('Player mapping must be one-to-one')
    if len(set(game_map.values())) != len(game_map):
        raise ValueError('Game mapping must be one-to-one')
    accepted=[]; unresolved=[]
    for row in rows:
        p=player_map.get(str(row['player_id'])); g=game_map.get(str(row['game_id']))
        ref=reference.get((g,p))
        if not p or not g or not ref or canonical(row['team'])!=canonical(ref['team']):
            unresolved.append({'player_id':row['player_id'],'game_id':row['game_id'],'reason':'Unmapped ID, missing reference or team mismatch'})
            continue
        accepted.append({**row,'player_id':p,'game_id':g,'team':ref['team']})
    return accepted,unresolved
