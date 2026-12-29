"""Read-only comparison of normalized provider snapshots against nflverse."""
import argparse,csv,json
from collections import Counter
from decimal import Decimal
from scoring import BASE,RULES,FORCED,new_season_rules
from pool_draft import POSITIONS, EXCLUDED
from identity import canonical

def normalize_position(value):
    key=" ".join(str(value or "").upper().split())
    return POSITIONS.get(key) or {"QUARTERBACK":"QB","RUNNING BACK":"RB","FULLBACK":"RB","FULL BACK":"RB","HALFBACK":"RB","HALF BACK":"RB","WIDE RECEIVER":"WR","TIGHT END":"TE","DEFENSIVE END":"DL","DEFENSIVE TACKLE":"DL","LINEBACKER":"LB","CORNERBACK":"DB","SAFETY":"DB","PUNTER":"P","PLACE KICKER":"K"}.get(key)

def number(v):
    if v is None or v=='': return None
    if isinstance(v,bool): raise ValueError('Boolean statistic')
    d=Decimal(str(v))
    if not d.is_finite(): raise ValueError('Nonfinite statistic')
    return d

def reference(path,season):
    rows={}
    with open(path,encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            if r['season']!=str(season) or r['season_type']!='POST': continue
            key=(r['game_id'],r['player_id'])
            if key in rows: raise ValueError('Duplicate reference row')
            from stat_controls import RECOVERY, recovery
            total=recovery(r)
            r[RECOVERY]=str(total) if total is not None else ''
            r.pop('fumble_recovery_own',None)
            rows[key]=r
    if not rows: raise ValueError('No reference records')
    return rows

def position_conflict(game, pid, row, record, position):
    provider = normalize_position(row.get('position'))
    if not provider or provider in EXCLUDED or not position or provider == position:
        return None
    return dict(game=game, player_id=pid, name=record.get('player_display_name'),
                team=record.get('team'), provider=row.get('position'),
                reference=record.get('position'), scoring_position=position)


def compare(ref, snapshots, approved_positions=None):
    conflicts=[]
    approved_positions=approved_positions or {}
    seen=set(); matched=set(); counts=Counter(); categories={k:Counter() for k in (*BASE,FORCED)}; differences=[]; unmatched=[]
    for s in snapshots:
        key=(s['game_id'],s['player_id'])
        if key in seen: raise ValueError('Duplicate provider row')
        seen.add(key)
        r=ref.get(key)
        if not r or canonical(s['team'])!=canonical(r['team']):
            unmatched.append(key); continue
        matched.add(key); counts['matched']+=1
        raw=r.get('position',s.get('position')); pos=normalize_position(approved_positions.get(key[1],raw)); weights=new_season_rules(r.get('season') or key[0].split('_')[0]); rules=weights.get(pos);
        if not rules and str(raw).strip().upper() in EXCLUDED and key[1] not in approved_positions: counts['ineligible_position']+=1
        provider_pos=normalize_position(s.get('position'))
        if provider_pos is None: counts['provider_position_unknown']+=1
        elif provider_pos in EXCLUDED: counts['provider_position_ineligible']+=1
        elif conflict := position_conflict(*key, s, r, pos):
            counts['position_disagreement']+=1
            conflicts.append(conflict)
        delta=Decimal(0); complete=True; changes={}
        for k in weights['QB']:
            a=number(r.get(k)); b=number(s['stats'].get(k))
            if a is None or b is None:
                categories[k]['unavailable']+=1; complete=False; continue
            if a==b: categories[k]['equal']+=1
            else:
                categories[k]['different']+=1; changes[k]={'reference':str(a),'provider':str(b)}
            if rules: delta+=(b-a)*Decimal(str(rules[k]))
        if not complete: counts['incomplete']+=1
        if not rules: counts['unknown_scoring_position']+=1
        if changes or not complete or not rules:
            differences.append(dict(game_id=key[0],player_id=key[1],name=r.get("player_display_name"),changes=changes,complete=complete,point_delta=str(delta) if complete and rules else None, comparable_point_delta=str(delta) if rules else None))
    return dict(position_conflicts=conflicts,reference_records=len(ref),provider_records=len(seen),counts=dict(counts),categories={k:dict(v) for k,v in categories.items()},unmatched=unmatched,reference_only=sorted(set(ref)-matched),differences=differences,provider_accuracy_verified=False)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('reference_csv'); p.add_argument('season'); p.add_argument('snapshots_json'); a=p.parse_args()
    with open(a.snapshots_json) as f: snapshots=json.load(f)
    print(json.dumps(compare(reference(a.reference_csv,a.season),snapshots),indent=2))
if __name__=='__main__': main()
