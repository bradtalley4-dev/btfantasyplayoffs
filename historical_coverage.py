"""Read-only reference scoring exposure audit; identity coverage is not stat coverage."""
import csv
from decimal import Decimal
from scoring import BASE, RULES
from identity import canonical

def audit(path, season, pool, mapping, rules=RULES):
    players={p['id']:p for p in pool}
    if len(players)!=len(pool) or len(set(mapping.values()))!=len(mapping):
        raise ValueError('Duplicate identity')
    incomplete=0
    mapped=set(mapping.values()); seen=set(); games=set(); missing=[]; covered=0; total=0
    with open(path, newline='', encoding='utf-8-sig') as f:
        reader=csv.DictReader(f)
        if not set(BASE)|{'season','season_type','game_id','player_id','team'} <= set(reader.fieldnames or []):
            raise ValueError('Missing reference columns')
        for row in reader:
            if row['season']!=str(season) or row['season_type']!='POST': continue
            game=row['game_id']; games.add(game); p=row['player_id']; key=(game,p)
            if key in seen: raise ValueError('Duplicate player-game')
            seen.add(key)
            if p not in players: continue
            info=players[p]
            if canonical(info['team'])!=canonical(row['team']): raise ValueError('Reference team mismatch')
            values={k:Decimal(row[k]) for k in rules[info['pos']] if row.get(k)}
            if not all(v.is_finite() for v in values.values()): raise ValueError('Nonfinite statistic')
            if len(values)<len(rules[info['pos']]): incomplete+=1
            points=sum((v*Decimal(str(rules[info['pos']][k])) for k,v in values.items()),Decimal(0))
            if not any(v and rules[info['pos']][k] for k,v in values.items()): continue
            total+=1
            if p in mapped: covered+=1
            else: missing.append(dict(player_id=p,name=info['name'],game=game,points=str(points)))
    if not games: raise ValueError('No postseason reference games')
    return dict(incomplete_reference_rows=incomplete,games=len(games),eligible_players=len(players),mapped_players=len(mapped & players.keys()),scoring_rows=total,mapped_scoring_rows=covered,unmapped_scoring_rows=missing,unmapped_absolute_points=str(sum((abs(Decimal(r['points'])) for r in missing),Decimal(0))),provider_stats_verified=False)
