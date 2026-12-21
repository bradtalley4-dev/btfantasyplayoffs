"""Supplement directory identity previews with season game observations.
Pure helper: no network, approval, or database writes.
"""
from collections import defaultdict
from identity import canonical
from provider_workflow import suffix_key
from provider_diagnostic import normalize_position
from pool_identity import preview

def supplement(pool, directory_report, game_rows, reviewed=None):
    pool=list(pool); reviewed=dict(reviewed or {})
    reserved={**reviewed, **{x['provider_id']:x['reference_id'] for x in directory_report['suggestions']}}
    observations=defaultdict(set)
    names=defaultdict(set)
    for row in game_rows:
        names[str(row['player_id'])].add(row['player_name'])
        observations[str(row['player_id'])].add((suffix_key(row['player_name']),canonical(row['team']),normalize_position(row.get('position'))))
    candidates=[]; conflicts=[]
    for pid, identities in observations.items():
        if pid in reserved: continue
        if len(identities)!=1:
            conflicts.append(pid); continue
        name,team,pos=next(iter(identities))
        if name and pos:
            candidates.append(dict(player_id=pid,player_name=name,team=team,position=pos))
    result=preview(pool,candidates,reserved)
    # Existing directory suggestions are never replaced by game evidence.
    return dict(suggestions=[{**x,'source':'season_game'} for x in result['suggestions']],
                position_review=result['position_review'], conflicting_observations=sorted(conflicts), approved=False,
                observed_players=len(observations),
                manual_observations=[dict(provider_id=p,name=sorted(names[p])[0],team=t,provider_position=pos) for p, identities in observations.items() if p not in reserved and len(identities)==1 for n,t,pos in identities if n and pos])

def retrieve_game_supplement(pool, directory_report, reference_games, reviewed=None, client=None, progress=None, cache=None):
    """Read-only bounded retrieval for explicitly selected postseason games."""
    from bdl_adapter import Client
    import re
    games=list(reference_games)
    if not 1<=len(games)<=13 or len(set(games))!=len(games):
        raise ValueError('Select 1–13 distinct postseason games')
    if any(not isinstance(g,str) or not re.fullmatch(r'20\d{2}_(?:19|20|21|22)_[A-Z]{2,3}_[A-Z]{2,3}',g) for g in games) or len({g[:4] for g in games})!=1:
        raise ValueError('Select postseason games from one season')
    client=client or Client()
    rows=[]; matched={}; cache_hits=0
    for game in games:
        if progress: progress(phase="games", completed=len(matched), total=len(games), game=game)
        cached=cache.get(game) if cache is not None else None
        if cached is None:
            external=str(client.find_game(game))
            batch=client.game_stats(external)
        else:
            external,batch=cached
            cache_hits+=1
        if external in matched.values(): raise ValueError('Duplicate provider game')
        teams={canonical(t) for t in game.split('_')[2:]}
        if any(str(r['game_id'])!=external or canonical(r['team']) not in teams for r in batch):
            raise ValueError('Unexpected game observation')
        if not batch: raise ValueError('No game observations returned')
        if cache is not None and cached is None: cache.put(game,(external,batch))
        matched[game]=external; rows.extend(batch)
    if progress: progress(phase="matching", completed=len(matched), total=len(games), game=None)
    return dict(supplement(pool,directory_report,rows,reviewed),matched_games=matched,provider_records=len(rows),cache_hits=cache_hits)


def merge_supplement(pool, directory, extra):
    """Combine read-only suggestions and recalculate uncovered metrics."""
    suggestions=directory['suggestions']+extra['suggestions']
    for key in ('provider_id','reference_id'):
        if len({r[key] for r in suggestions})!=len(suggestions):
            raise ValueError('Conflicting supplementary identity')
    covered={r['reference_id'] for r in extra['suggestions']}
    uncovered=[p for p in directory['uncovered_pool'] if p['id'] not in covered]
    return dict(directory,suggestions=suggestions,uncovered_pool=uncovered,
                uncovered_active=sum(p.get('status') in ('ACT','ACTIVE') for p in uncovered),
                uncovered_eight_games=sum(int(p.get('reference_games') or 0)>=8 for p in uncovered),
                season_game_report=extra)


def discover_games(season, schedule):
    """Use completed schedule rows only; never guess future matchups."""
    from pool_draft import rows
    import re
    result=[]
    rounds={'WC':19,'DIV':20,'CON':21,'SB':22}
    for row in rows(schedule, {'season','game_type','game_id','away_team','home_team','away_score','home_score'}):
        if row['season']!=str(season) or row['game_type'] not in rounds: continue
        if not row['away_score'].strip() or not row['home_score'].strip(): continue
        game=row['game_id']
        if not re.fullmatch(str(season)+r'_'+str(rounds[row['game_type']])+r'_[A-Z]{2,3}_[A-Z]{2,3}',game):
            raise ValueError('Invalid postseason schedule game ID')
        if list(map(canonical,game.split('_')[2:])) != [canonical(row['away_team']),canonical(row['home_team'])]:
            raise ValueError('Schedule game teams disagree')
        result.append(game)
    if len(result)>13 or len(set(result))!=len(result): raise ValueError('Invalid postseason schedule coverage')
    return sorted(result)
