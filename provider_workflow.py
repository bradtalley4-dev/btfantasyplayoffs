"""Isolated one-game historical comparison, with explicitly reviewed IDs."""
import tempfile
from pathlib import Path
from bdl_adapter import Client
from provider_diagnostic import reference, compare
from provider_identity import translate
from updates import HTTPSProvider
from identity import canonical
import unicodedata

def name_key(name):
    return "".join(c for c in unicodedata.normalize("NFKD",str(name or "")).casefold() if c.isalnum())

def suggestions(rows, ref, reviewed):
    """Suggest exact name/team matches for human review only."""
    out=[]
    for row in rows:
        pid=str(row["player_id"])
        if pid in reviewed: continue
        name=name_key(row.get("player_name"))
        if not name: continue
        candidates=[p for (_,p),r in ref.items() if canonical(r["team"])==canonical(row["team"]) and name==name_key(r.get("player_display_name")) and p not in reviewed.values()]
        if len(candidates)==1: out.append(dict(provider_id=pid,reference_id=candidates[0],name=row["player_name"],team=row["team"]))
    return out


def run(year, game, external_game, player_map, *, client=None, source=None):
    if type(year) is not int or not 2023 <= year <= 2026: raise ValueError('Select a supported historical season')
    if not isinstance(game,str) or not game.startswith(str(year)+'_'): raise ValueError('Invalid reference game')
    if not isinstance(external_game,str) or (external_game and not external_game.isdigit()): raise ValueError('Invalid provider game ID')
    if not isinstance(player_map,dict) or len(player_map)>300 or any(not isinstance(k,str) or not k.isdigit() or not isinstance(v,str) or not v for k,v in player_map.items()): raise ValueError('Invalid reviewed player mapping')
    source=source or HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv')
    client=client or Client()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'reference.csv'; source.fetch(path)
        ref={k:v for k,v in reference(path,year).items() if k[0]==game}
    if not ref: raise ValueError('Reference game not found')
    automatic=not external_game
    if automatic: external_game=client.find_game(game)
    rows=client.game_stats(external_game)
    accepted,unresolved=translate(rows,player_map,{external_game:game},ref)
    result=compare(ref,accepted)
    from collections import Counter
    from provider_diagnostic import number
    result['raw_positions']=dict(Counter(str(r.get('position')) for r in rows))
    result['raw_field_coverage']={k:dict(Counter(r.get('raw_field_states',{}).get(k,'absent') for r in rows)) for k in sorted({k for r in rows for k in r.get('raw_field_states',{})})}
    result['missing_nonzero_reference']=[dict(player_id=r['player_id'],name=ref[(r['game_id'],r['player_id'])].get('player_display_name'),category=k,reference=str(number(ref[(r['game_id'],r['player_id'])][k]))) for r in accepted for k,v in r['stats'].items() if v is None and number(ref[(r['game_id'],r['player_id'])][k]) not in (None,0)]
    # Include candidate values alongside reference values, without promoting them to scoring stats.
    result['candidate_events']=[]
    for r in accepted:
        refrow=ref[(r['game_id'],r['player_id'])]
        components=r.get('candidate_components',{})
        targets=('fumble_recovery_opp','def_tds','special_teams_tds','punt_return_yards')
        if any(number(v) not in (None,0) for v in components.values()) or any(number(refrow[k]) not in (None,0) for k in targets):
            result['candidate_events'].append(dict(player_id=r['player_id'],name=refrow.get('player_display_name'),components=components,reference={k:refrow[k] for k in targets},provider_punt_return_yards=r['stats'].get('punt_return_yards')))
    result['null_reference_zero_counts']={k:sum(r['stats'].get(k) is None and number(ref[(r['game_id'],r['player_id'])][k])==0 for r in accepted) for k in result['categories']}
    result['reference_only_details']=[dict(player_id=p,name=ref[(g,p)].get('player_display_name'),position=ref[(g,p)].get('position'),nonzero={k:ref[(g,p)][k] for k in result['categories'] if number(ref[(g,p)][k]) not in (None,0)}) for g,p in result['reference_only']]
    result.update(mapping_suggestions=suggestions(rows,ref,player_map),raw_provider_records=len(rows),unresolved=unresolved,official_database_changed=False,reference_game=game,provider_game=external_game,automatic_game_match=automatic)
    return result
