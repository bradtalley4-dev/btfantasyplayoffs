"""Game-level diagnostics. Never infer a zero from an unavailable field."""
from collections import defaultdict
from decimal import Decimal
import json

from identity import canonical
from provider_workflow import suffix_key

GROUPS = (
    ('def_sacks','def_qb_hits','def_tackles_for_loss','def_tackles_solo',
     'def_tackle_assists','def_pass_defended'),
    ('passing_yards','passing_tds','passing_interceptions'),
    ('carries','rushing_yards','rushing_tds'),
    ('receptions','receiving_yards','receiving_tds'),
)


def unavailable(rows):
    # Only compare fields normally populated together. Sparse event columns
    # (e.g. interceptions and returns) have no guaranteed observations.
    present = {k for row in rows for k,v in row['stats'].items() if v is not None}
    return [k for group in GROUPS if len(present.intersection(group)) >= 2
            for k in group if k not in present]


def capture(db, season, game, rows, mapping, pool):
    unmatched = []
    seen = set()
    for row in rows:
        pid = row['player_id']
        if pid in seen:
            raise ValueError('Duplicate player-game')
        seen.add(pid)
        ref = pool.get((game,mapping.get(pid)))
        if ref and canonical(ref['team']) == canonical(row['team']):
            continue
        stats = {k:v for k,v in {**row['stats'], **row.get('candidate_components',{})}.items()
                 if v is not None and float(v)}
        if stats:
            unmatched.append(dict(id=pid, name=row.get('player_name') or pid,
                                  team=row['team'], stats=stats))
    payload = dict(missing=unavailable(rows), unmatched=unmatched, empty=not rows)
    old=db.execute('SELECT payload FROM review_coverage WHERE season=? AND game=?',(season,game)).fetchone()
    if old:
        previous=json.loads(old[0])
        previous.pop('reviewed',[])
        if previous==payload:
            return
    db.execute('INSERT OR REPLACE INTO review_coverage VALUES (?,?,?)',
               (season,game,json.dumps(payload,sort_keys=True)))


def warnings(db, season, include_reviewed=False):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='review_coverage'").fetchone():
        return []
    out = []
    for game, payload, status in db.execute('''SELECT c.game,c.payload,s.status
            FROM review_coverage c JOIN game_score s USING(season,game)
            WHERE c.season=? ORDER BY c.game''',(season,)):
        data = json.loads(payload)
        start=len(out)
        if status in ('reported','final'):
            if data['empty']:
                out.append(dict(game=game,priority='High',kind='No provider records'))
            for k in data['missing']:
                out.append(dict(game=game,priority='Medium',kind='Category unavailable',category=k))
        for player in data['unmatched']:
            out.append(dict(game=game,priority='High',kind='Unmatched scoring record',**player))
        if not include_reviewed:
            out[start:]=[a for a in out[start:] if a not in data.get('reviewed',[])]
    return out


def acknowledge(db,season,alert,reason):
    import time
    if alert not in warnings(db,season) or not isinstance(reason,str) or not 0<len(reason.strip())<=1000:
        raise ValueError('Current coverage warning and review reason required')
    key=season,alert['game']
    payload=json.loads(db.execute('SELECT payload FROM review_coverage WHERE season=? AND game=?',key).fetchone()[0])
    payload.setdefault('reviewed',[]).append(alert)
    db.execute('UPDATE review_coverage SET payload=? WHERE season=? AND game=?',(json.dumps(payload),*key))
    db.execute('INSERT INTO audit VALUES (?,?,?)',(season,time.time(),json.dumps(
        dict(event='Coverage review',alert=alert,reason=reason.strip()))))


def annotate(rows):
    touchdown = defaultdict(list)
    for item in rows:
        key = item['game'],item['player']
        if item['category'] in ('def_tds','special_teams_tds') and (
                item['signals'] or float(item['official'] or 0) or
                float((item['override'] or {}).get('value',0))):
            touchdown[key].append(item)
        item['priority'] = 'High' if (item['signals'] or item['missing_positive']
            or item['observation_source']=='retained' or
            (item['dispute'] and any(float(v)==0 for v in item['dispute'].values()))) else 'Medium'
    for group in touchdown.values():
        if len(group)>1:
            for item in group:
                item['related_touchdown'] = next(other['category'] for other in group if other is not item)
    return sorted(rows,key=lambda r:r['priority'])


def delta(dispute, weight, sb):
    if not dispute:
        return None
    base=(Decimal(dispute['live'])-Decimal(dispute['supplement']))*Decimal(str(weight))
    power=base*Decimal('1.25')
    return dict(base=str(base),power=str(power),bonus=str(base/4 if sb else 0),
                power_bonus=str(power/4 if sb else 0))


def alias_suggestions(unresolved, missing, mapping, approved):
    """Suggest only. Require a unique same-game/team surname in both directions."""
    reserved=set(approved.values())
    def key(game,team,name):
        parts=(name or '').replace(',',' ').split()
        if parts and parts[-1].lower().strip('.') in ('jr','sr','ii','iii','iv','v'):
            parts.pop()
        if len(parts)<2 or not game:
            return None
        return game,canonical(team),suffix_key(parts[-1])
    left=defaultdict(list)
    right=defaultdict(list)
    for row in unresolved:
        left[key(mapping.get(row['game_id']),row['team'],row['player'])].append(row)
    for row in missing:
        right[key(row['game'],row['team'],row['player'])].append(row)
    candidates={}
    forward=defaultdict(set)
    reverse=defaultdict(set)
    for group, players in left.items():
        if not group or len(players)!=1 or len(right[group])!=1:
            continue
        a,b=players[0],right[group][0]
        pid,rid=a['player_id'],b['reference_id']
        if pid in approved or rid in reserved or not pid.isdigit() or not rid.startswith('00-'):
            continue
        forward[pid].add(rid)
        reverse[rid].add(pid)
        candidates.setdefault((pid,rid),dict(provider_id=pid,reference_id=rid,team=a['team'],
            provider_name=a['player'],reference_name=b['player'],games=[]))['games'].append(group[0])
    return [row for (pid,rid),row in candidates.items() if len(forward[pid])==len(reverse[rid])==1]
