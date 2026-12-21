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
    for p in provider_players: peers[(key(p['player_name'],p['team']),normalize_position(p.get('position')))]+=1
    suggestions=[]; unresolved=[]; retained=[]; position_review=[]
    name_peers=Counter(key(p['player_name'],p['team']) for p in provider_players)
    for p in provider_players:
        pid=str(p['player_id']); k=key(p['player_name'],p['team']); name_candidates=refs[k]
        pos=normalize_position(p.get('position'))
        candidates=[r for r in name_candidates if r['pos']==pos]
        if pid in reviewed:
            if any(r['id']==reviewed[pid] and r['pos']==pos for r in candidates): retained.append(pid)
            else: unresolved.append(dict(provider_id=pid,reason='Existing mapping requires review'))
        elif k[1] and peers[(k,pos)]==1 and len(candidates)==1 and candidates[0]['pos']==pos and candidates[0]['id'] not in reviewed.values():
            suggestions.append(dict(provider_id=pid,reference_id=candidates[0]['id'],name=p['player_name'],team=k[0],position=pos))
        else:
            reason = ('No pool name/team match' if not name_candidates else 'Position mismatch' if not candidates else 'Ambiguous compatible identity' if len(candidates)!=1 or peers[(k,pos)]!=1 else 'Reference already claimed')
            unresolved.append(dict(provider_id=pid,reason=reason))
            if (reason == 'Position mismatch' and k[1] and name_peers[k]==1
                    and len(name_candidates)==1 and name_candidates[0]['id'] not in reviewed.values()
                    and {pos,name_candidates[0]['pos']} == {'DL','LB'}):
                r=name_candidates[0]
                position_review.append(dict(provider_id=pid,reference_id=r['id'],name=r['name'],team=k[0],provider_position=pos,position=r['pos'],requires_individual_review=True))
    covered={r['reference_id'] for r in suggestions}|{reviewed[p] for p in retained}
    uncovered=[p for p in pool if p['id'] not in covered]
    uncovered.sort(key=lambda p:(p.get('status') not in ('ACT','ACTIVE'),-int(p.get('reference_games') or 0),p['team'],p['name'],p['id']))
    return dict(suggestions=suggestions,position_review=position_review,unresolved=unresolved,retained=retained,uncovered_pool=uncovered,approved=False,
                uncovered_active=sum(p.get('status') in ('ACT','ACTIVE') for p in uncovered),
                uncovered_eight_games=sum(int(p.get('reference_games') or 0)>=8 for p in uncovered),
                unresolved_reasons=dict(Counter(p['reason'] for p in unresolved)))

def retrieve_preview(pool, team_ids, reviewed=None, client=None, cache=None, progress=None):
    """Read-only provider retrieval and matching; caller supplies reviewed team IDs."""
    from bdl_adapter import Client
    client=client or Client()
    pool=list(pool)
    resolved=client.team_ids({p["team"] for p in pool}) if not team_ids else None
    ids=list(resolved.values()) if resolved else team_ids
    # Cache only completed directory retrievals, scoped to the exact team set.
    cache_key=tuple(sorted(set(str(i) for i in ids)))
    rows=cache.get(cache_key) if cache is not None else None
    cache_hit=rows is not None
    if not cache_hit:
        rows=client.players(ids,progress=progress) if progress is not None else client.players(ids)
        if cache is not None and rows:
            cache.put(cache_key,rows)
    if progress is not None:
        progress(directory_records=len(rows),directory_cache_hit=cache_hit)
    # Keep every same-name/team candidate (including incompatible positions) and
    # previously reviewed ID, so filtering cannot conceal ambiguity or conflicts.
    keys={(canonical(p['team']),suffix_key(p['name'])) for p in pool}
    reviewed=reviewed or {}
    candidates=[p for p in rows if (canonical(p['team']),suffix_key(p['player_name'])) in keys or str(p['player_id']) in reviewed]
    result=preview(pool,candidates,reviewed)
    return dict(result,provider_records=len(rows),candidate_records=len(candidates),
                directory_cache_hit=cache_hit,outside_pool_candidates=len(rows)-len(candidates),resolved_teams=resolved,historical_roster_verified=False)
