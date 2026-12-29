"""In-memory identity suggestions and hypothetical scoring for the postseason audit."""
from collections import Counter, defaultdict
from decimal import Decimal

from identity import canonical
from provider_diagnostic import normalize_position, number, position_conflict
from provider_identity import translate
from provider_workflow import name_key, suffix_key
from scoring import BASE, FORCED, new_season_rules
from stat_controls import RECOVERY, TOUCHDOWNS

# Only expand full first names. Never guess from an initial or surname alone.
ALIASES = dict(mike='michael', matt='matthew', chris='christopher', rob='robert',
               bob='robert', will='william', bill='william', dan='daniel',
               joe='joseph', nick='nicholas', ben='benjamin', josh='joshua')


def variant(name):
    parts = str(name or '').strip().split(None, 1)
    if len(parts) != 2:
        return ''
    first, last = name_key(parts[0]), suffix_key(parts[1])
    return (ALIASES.get(first, first), last) if len(first)>1 and last else ''


def historical_ids(rows, ref, mapping, approved):
    """Require uniqueness in both feeds and consistent IDs across the whole run."""
    by_name = defaultdict(set)
    peers = defaultdict(set)
    proposals = defaultdict(set)
    reverse = defaultdict(set)
    reasons = {}
    reserved = set(approved.values())
    for (game, pid), record in ref.items():
        key = variant(record.get('player_display_name'))
        if key and pid:
            by_name[game, canonical(record['team']), key].add(pid)
    for row in rows:
        peers[mapping.get(row['game_id']), canonical(row['team']),
              variant(row['player_name'])].add(row['player_id'])
    for row in rows:
        pid = row['player_id']
        if pid in approved:
            continue
        key = mapping.get(row['game_id']), canonical(row['team']), variant(row['player_name'])
        candidates = by_name[key]
        if not candidates:
            continue
        if len(candidates)!=1 or len(peers[key])!=1:
            reasons[pid] = 'Ambiguous name'
            continue
        target = next(iter(candidates))
        if target in reserved:
            reasons[pid] = 'Reserved by approved identity'
            continue
        proposals[pid].add(target)
        reverse[target].add(pid)
    result = {}
    for pid, targets in proposals.items():
        if len(targets)!=1 or any(len(reverse[t])!=1 for t in targets):
            reasons[pid] = 'Conflicting seasonal IDs'
        if pid not in reasons:
            result[pid] = next(iter(targets))
    return result, reasons


def impact(delta, game):
    power = delta * Decimal('1.25')
    bonus = Decimal('.25') if game.split('_')[1]=='22' else Decimal(0)
    return dict(base=str(delta), power=str(power), bonus=str(delta*bonus),
                power_bonus=str(power*bonus))


def compare_reference(rows, games, ref, identities):
    pairs = {}
    for game in {g for g,p in ref}:
        year, week, away, home = game.split('_')
        pair = canonical(away), canonical(home)
        if pair in pairs:
            raise ValueError('Ambiguous matchup')
        pairs[pair] = game
    rules = new_season_rules(year)
    mapping = {gid:pairs[g['teams']] for gid,g in games.items() if g['teams'] in pairs}
    inferred, reasons = historical_ids(rows, ref, mapping, identities)
    # Restrict proposed IDs to the actual matching name for each game.
    prepared = []
    unresolved = []
    for row in rows:
        pid = row['player_id']
        target = ref.get((mapping.get(row['game_id']), inferred.get(pid)))
        if pid in inferred and (not target or variant(target.get('player_display_name')) != variant(row['player_name'])):
            unresolved.append(dict(game_id=row['game_id'], player_id=pid, reason='No matching name in game'))
        else:
            prepared.append(dict(row, provider_id=pid))
    matched, rejected = translate(prepared, {**identities, **inferred}, mapping, ref)
    unresolved.extend(rejected)
    index = {(r['game_id'],r['player_id']):r for r in rows}
    for item in unresolved:
        row = index[item['game_id'], item['player_id']]
        item.update(player=row['player_name'], team=row['team'], stats=row['stats'],
                    reason=reasons.get(item['player_id'], item['reason']))
    seen, differences, events, checks, matches = set(), [], [], [], []
    counts = {k:Counter() for k in (*BASE,FORCED) if k not in TOUCHDOWNS}
    conflicts = []
    for row in matched:
        key = row['game_id'], row['player_id']
        seen.add(key)
        record = ref[key]
        pos = normalize_position(record.get('position') or row.get('position'))
        if conflict := position_conflict(*key, row, record, pos):
            conflicts.append(conflict)
        weights = rules.get(pos)
        info = dict(game=key[0], player=row['player_name'], team=row['team'],
                    provider_id=row['provider_id'], reference_id=key[1],
                    method='approved' if row['provider_id'] in identities else 'historical')
        matches.append(dict(**info, reference_name=record.get('player_display_name'), position=pos,
                            provider=row['stats'], reference={k:record.get(k) for k in (*BASE,FORCED)}))
        for k, count in counts.items():
            a, b = number(record.get(k)), number(row['stats'].get(k))
            if a is None or b is None:
                count['unavailable'] += 1
                count['both_missing' if a is b else 'provider_missing' if b is None else 'reference_missing'] += 1
                if not (a or b):
                    continue
            elif a == b:
                count['equal'] += 1
                continue
            else:
                count['different'] += 1
            # An unavailable value has no measurable delta.
            estimate = None
            if weights and k in weights and None not in (a,b):
                estimate = impact((b-a)*Decimal(str(weights[k])), key[0])
            differences.append(dict(**info, category=k, provider=row['stats'].get(k),
                                    reference=record.get(k), impact=estimate))
        for k, fields in TOUCHDOWNS.items():
            reports = {f:row['candidate_components'].get(f) for f in fields}
            positive = [v for v in reports.values() if number(v)]
            if positive or number(record.get(k)):
                checks.append(dict(**info, category=k, reports=reports, reference=record.get(k),
                                   overlap=len(positive)>1,
                                   per_touchdown=impact(Decimal(str(weights[k])),key[0]) if weights else None))
    missing = []
    for key, record in ref.items():
        name = record.get('player_display_name') or key[1]
        if key not in seen:
            missing.append(dict(game=key[0], player=name, team=record['team'], reference_id=key[1],
                                stats={k:record.get(k) for k in (*BASE,FORCED)}))
        for k in (*TOUCHDOWNS, RECOVERY):
            value = number(record.get(k))
            if value:
                events.append(dict(game=key[0], player=name, category=k, value=str(value), matched=key in seen))
    from reliability import alias_suggestions
    aliases = alias_suggestions(unresolved,missing,mapping,identities)
    return dict(position_conflicts=conflicts, aliases=aliases,records=len(ref), games=len(pairs), matched=len(seen), unresolved=unresolved,
                unmatched_reference=sorted(set(ref)-seen), categories=counts, matches=matches,
                methods=Counter(m['method'] for m in matches), missing_players=missing,
                differences=differences, events=events, touchdowns=checks)
