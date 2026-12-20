"""Read-only preseason identity preview; never approves or writes mappings."""
from collections import Counter, defaultdict
from identity import canonical
from provider_workflow import suffix_key
from provider_diagnostic import normalize_position

def preview(pool, provider_players, reviewed=None):
    reviewed=dict(reviewed or {})
    if len(set(reviewed.values()))!=len(reviewed):
        raise ValueError('Reviewed mapping must be one-to-one')
    pool=list(pool); provider_players=list(provider_players)
    if len({p['id'] for p in pool})!=len(pool) or len({str(p['player_id']) for p in provider_players})!=len(provider_players):
        raise ValueError('Duplicate identity in input')
    def key(name,team): return canonical(team),suffix_key(name)
    refs=defaultdict(list); peers=Counter()
    for p in pool: refs[key(p['name'],p['team'])].append(p)
    for p in provider_players: peers[key(p['player_name'],p['team'])]+=1
    suggestions=[]; unresolved=[]; retained=[]
    for p in provider_players:
        pid=str(p['player_id']); k=key(p['player_name'],p['team']); candidates=refs[k]
        pos=normalize_position(p.get('position'))
        if pid in reviewed:
            if any(r['id']==reviewed[pid] and r['pos']==pos for r in candidates): retained.append(pid)
            else: unresolved.append(dict(provider_id=pid,reason='Existing mapping requires review'))
        elif k[1] and peers[k]==1 and len(candidates)==1 and candidates[0]['pos']==pos and candidates[0]['id'] not in reviewed.values():
            suggestions.append(dict(provider_id=pid,reference_id=candidates[0]['id'],name=p['player_name'],team=k[0],position=pos))
        else: unresolved.append(dict(provider_id=pid,reason='No unique compatible unclaimed identity'))
    covered={r['reference_id'] for r in suggestions}|{reviewed[p] for p in retained}
    return dict(suggestions=suggestions,unresolved=unresolved,retained=retained,uncovered_pool=[p for p in pool if p['id'] not in covered],approved=False)

def retrieve_preview(pool, team_ids, reviewed=None, client=None):
    """Read-only provider retrieval and matching; caller supplies reviewed team IDs."""
    from bdl_adapter import Client
    client=client or Client()
    pool=list(pool)
    resolved=client.team_ids({p["team"] for p in pool}) if not team_ids else None
    rows=client.players(list(resolved.values()) if resolved else team_ids)
    result=preview(pool,rows,reviewed)
    return dict(result,provider_records=len(rows),resolved_teams=resolved,historical_roster_verified=False)
