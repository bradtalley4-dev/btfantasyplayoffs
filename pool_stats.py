"""Regular-season reference scores, never postseason scoring records."""
from decimal import Decimal, InvalidOperation
from stat_controls import RECOVERY, recovery
from scoring import BASE, new_season_rules
from pool_draft import rows

def enrich(draft, path, *, scoring_rules=None):
    players={p['id']:p for p in draft['players']}
    for p in players.values():
        p['weekly']=[]
    totals={}; seen=set(); rules=scoring_rules or new_season_rules(draft['season'])
    fields=set(rules['QB'])
    for r in rows(path, {'season','season_type','week','player_id','game_id'}|set(BASE)):
        if r['season']!=draft['season'] or r['season_type']!='REG' or r['player_id'] not in players or int(r['week'])>draft['week']: continue
        i=r['player_id']; key=(i,r['game_id'])
        if not key[1] or key in seen: raise ValueError('Duplicate or missing regular-season game ID')
        seen.add(key)
        try:
            values={k:Decimal(r[k]) for k in fields if r.get(k)}
            total_recovered=recovery(r)
            if total_recovered is not None: values[RECOVERY]=total_recovered
            else: values.pop(RECOVERY,None)
        except InvalidOperation as e: raise ValueError('Invalid regular-season statistic') from e
        if not all(v.is_finite() for v in values.values()): raise ValueError('Nonfinite regular-season statistic')
        week=int(r['week'])
        if not 1<=week<=18 or any(v['week']==week for v in players[i]['weekly']):
            raise ValueError('Invalid or duplicate regular-season player week')
        players[i]['weekly'].append(dict(week=week,team=r.get('team'),opponent=r.get('opponent_team'),
            missing=sorted(fields-values.keys()),values={k:str(v) for k,v in values.items()}))
        if not values: continue
        points=sum(v*Decimal(str(rules[players[i]['pos']][k])) for k,v in values.items())
        total,count=totals.get(i,(Decimal(0),0)); totals[i]=(total+points,count+1)
    for i,p in players.items():
        total,count=totals.get(i,(Decimal(0),0))
        p['reference_games']=count
        p['reference_ppg']=float(total/count) if count else None
    return draft
