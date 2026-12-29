"""Read-only aggregation of identity-validated player/game previews.
Caller supplies expected player/game rows, including missing snapshots.
"""
from scoring import D, ROUNDS
from backend import conf
from provisional import player_preview


def standings(entries, pool, games, expected, snapshots, rules=None, changes=None):
    expected=list(expected)
    if len(set(expected))!=len(expected) or not set(snapshots)<=set(expected):
        raise ValueError('Unexpected or duplicate player-game key')
    scores={}
    for game,player in expected:
        team,pos=pool[player]; round_,home,away=games[game]
        if round_ not in ROUNDS or team not in (home,away):
            raise ValueError('Invalid player-game metadata')
        snap=snapshots.get((game,player))
        p=player_preview(snap,pos,rules) if snap is not None else None
        scores.setdefault(player,[]).append((game,round_,team,p))
    result=[]
    for e in entries:
        rounds=dict.fromkeys(ROUNDS,D(0)); bonus=D(0); pending=[]; players=[]
        if len(set(e['picks'].values()))!=len(e['picks']): raise ValueError('Duplicate roster player')
        for slot,player in e['picks'].items():
            if player not in pool: raise ValueError('Unknown roster player')
            pr=dict.fromkeys(ROUNDS,D(0)); pb=D(0); missing=0
            overrides=(changes or {}).get(e['name'],{}).get(player,{})
            for game,r,team,p in scores.get(player,[]):
                change=overrides.get(r,{})
                source=change.get('target') or player
                power=slot.split('-')[0] in ('AFC','NFC')
                if change.get('credit') is not None:
                    points=D(change['credit'])*(D('1.25') if power else D(1))
                else:
                    if source!=player:
                        p=next((snap for g,_,_,snap in scores.get(source,[]) if g==game),None)
                    if p is None or not p['complete']: pending.append((game,source)); missing+=1
                    if p is None: continue
                    points=D(p['power_points'] if power else p['points'])
                rounds[r]+=points; pr[r]+=points
                if r=='SB' and e['pred'].get(conf(team))==team: bonus+=points*D('.25'); pb+=points*D('.25')
            players.append(dict(id=player,rounds={k:str(v) for k,v in pr.items()},bonus=str(pb),total=str(sum(pr.values(),D(0))+pb),pending_count=missing))
        result.append(dict(name=e['name'],rounds=rounds,bonus=bonus,total=sum(rounds.values(),D(0))+bonus,pending=pending,players=players,official=False))
    result.sort(key=lambda x:(-x['total'],x['name']))
    for field in ('total',*ROUNDS):
        value=lambda x: x['total'] if field=='total' else x['rounds'][field]
        last=None
        for i,x in enumerate(sorted(result,key=lambda x:-value(x))):
            if last is None or value(x)!=last: rank=i+1
            x.setdefault('ranks',{})[field]=rank; last=value(x)
    for x in result:
        x['total']=str(x['total']); x['bonus']=str(x['bonus']); x['rounds']={k:str(v) for k,v in x['rounds'].items()}
    return result
