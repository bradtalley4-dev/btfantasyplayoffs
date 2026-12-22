"""Per-field corrections. Call writers inside the competition's write transaction."""
import json
import math
import time

RECOVERY = 'fumble_recovery_opp'  # persisted coefficient key, including legacy rule sets
TOUCHDOWNS = {
    'def_tds': ('fumbles_touchdowns', 'interception_touchdowns'),
    'special_teams_tds': ('kick_return_touchdowns', 'punt_return_touchdowns'),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS stat_override(
 season TEXT, game TEXT, player TEXT, category TEXT, original TEXT, value TEXT NOT NULL,
 source TEXT NOT NULL, at REAL NOT NULL, applied INTEGER NOT NULL,
 PRIMARY KEY(season,game,player,category));
CREATE TABLE IF NOT EXISTS stat_provider(
 season TEXT, game TEXT, player TEXT, payload TEXT NOT NULL,
 PRIMARY KEY(season,game,player));
"""


def overrides(db, key):
    rows = db.execute('SELECT category,original,value,source,at,applied FROM stat_override '
                      'WHERE season=? AND game=? AND player=?', key)
    return {k: dict(original=o, value=v, source=s, at=t, applied=bool(a))
            for k, o, v, s, t, a in rows}


def read_row(db, key, provider=False):
    sql = 'SELECT payload FROM stat_provider' if provider else 'SELECT values_json FROM stat'
    row = db.execute(sql + ' WHERE season=? AND game=? AND player=?', key).fetchone()
    return json.loads(row[0]) if row else {}


def write_row(db, key, values, provider=False):
    table = 'stat_provider' if provider else 'stat'
    db.execute(f'INSERT OR REPLACE INTO {table} VALUES (?,?,?,?)', (*key, json.dumps(values, sort_keys=True)))


def correct(db, key, field, value, original, source, applied):
    if value is not None:
        if type(value) not in (int, float) or abs(value) > 1e9 or not math.isfinite(value):
            raise ValueError('Invalid correction')
        if field in (*TOUCHDOWNS, RECOVERY) and (value < 0 or int(value) != value):
            raise ValueError('Enter a nonnegative whole count')
    now = time.time()
    previous = overrides(db, key).get(field)
    if previous:
        original = previous['original']
    if value is None:
        if not previous:
            raise ValueError('No active override')
        db.execute('DELETE FROM stat_override WHERE season=? AND game=? AND player=? AND category=?',
                   (*key, field))
    else:
        db.execute('INSERT OR REPLACE INTO stat_override VALUES (?,?,?,?,?,?,?,?,?)',
                   (*key, field, original, str(value), source, now, int(applied)))
    event = dict(event='Remove override' if value is None else 'Stat override', game=key[1],
                 player=key[2], category=field, original=original, value=value, source=source, at=now)
    db.execute('INSERT INTO audit VALUES (?,?,?)', (key[0], now, json.dumps(event)))


def manual(db, key, values):
    old = read_row(db, key)
    from reconciliation_store import ReviewStore
    review = ReviewStore.__new__(ReviewStore)
    review.db = db
    raw = review.get(*key, raw=True) or {}
    provider = read_row(db, key, True)
    if old and not provider:
        # Preserve pre-migration official values for restoration.
        active = overrides(db, key)
        write_row(db, key, {k: v for k, v in old.items() if k not in active}, True)
    for k, v in values.items():
        if k not in old or float(old[k]) != v:
            original = provider.get(k, old.get(k, raw.get('values', {}).get(k)))
            if raw.get('candidates', {}).get(k):
                original = json.dumps(raw['candidates'][k], sort_keys=True)
            correct(db, key, k, v, original, 'commissioner', True)
    # Blank inputs cannot erase previously recorded statistics.
    # An explicit empty commissioner record still acknowledges player coverage.
    write_row(db, key, {**old, **values})


def relevant(position, field, values):
    """Suppress only missing off-role groups. Always retain actual observations."""
    if values.get(field) is not None:
        return True
    for prefix, positions in [('passing_', ('QB',)), ('def_', ('DL','LB','DB')),
                              ('receiv', ('RB','WR','TE')), ('rush', ('QB','RB','WR','TE'))]:
        def member(k):
            return k.startswith(prefix) or (prefix == 'rush' and k == 'carries') or (
                prefix == 'receiv' and k == 'receptions')
        if member(field):
            return position in positions or any(member(k) and v is not None and float(v) != 0
                                                for k, v in values.items())
    return True


def recovery(row):
    """nflverse splits recoveries by possession. Never add a total to its parts."""
    from provider_diagnostic import number
    total = number(row.get('fumbles_recovered'))
    if total is not None:
        return total
    opp = number(row.get(RECOVERY))
    if 'fumble_recovery_own' not in row:
        return opp
    own = number(row['fumble_recovery_own'])
    return own + opp if own is not None and opp is not None else None


def import_values(db, key, values):
    """Only import known observations. Preserve published values while review is pending."""
    previous = read_row(db, key)
    active = overrides(db, key)
    write_row(db, key, values, True)
    result = dict(previous)
    for k, v in values.items():
        if k in active:
            if active[k]['applied']:
                result[k] = active[k]['value']
        elif v is not None and not (k in TOUCHDOWNS and v):
            result[k] = v
    return result


def items(store, season):
    from reconciliation_store import ReviewStore
    from provisional import player_preview
    db = store.db
    review = ReviewStore.__new__(ReviewStore)
    review.db = db
    keys = set()
    for table in ('review_snapshot', 'stat_override', 'stat_provider'):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            keys.update(db.execute(f'SELECT game,player FROM {table} WHERE season=?', (season,)))
    results = []
    for game, player in sorted(keys):
        key = (season, game, player)
        who = db.execute('''SELECT p.name,p.pos FROM player p JOIN game g ON p.season=g.season
                            AND p.team IN (g.home,g.away) WHERE p.season=? AND g.id=? AND p.id=?''', key).fetchone()
        if not who:
            continue
        name, pos = who
        active = overrides(db, key)
        provider = read_row(db, key, True)
        official = read_row(db, key)
        published = bool(provider) or bool(db.execute('SELECT 1 FROM stat WHERE season=? AND game=? AND player=?', key).fetchone())
        snap = review.get(*key)
        raw = review.get(*key, raw=True) if snap else {}
        fields = set(active)
        if snap:
            check = player_preview(snap, pos)
            fields.update(check['pending'] + check['unresolved'])
        for k, v in provider.items():
            if (v is None and relevant(pos, k, provider)) or (k in TOUCHDOWNS and v is not None and float(v) and
                    (k not in official or float(official[k]) != float(v))):
                fields.add(k)
        for k in sorted(fields):
            signals = dict(raw.get('candidates', {}).get(k, {}))
            if snap and not signals:
                signals.update(snap.get('candidates', {}).get(k, {}))
            if k in TOUCHDOWNS and provider.get(k) is not None and float(provider[k]):
                signals['import'] = provider[k]
            item = dict(season=season, game=game, player=player, name=name, category=k,
                        override=active.get(k), provider=provider.get(k),
                        observed=raw.get('values', {}).get(k), signals=signals,
                        observation_source=raw.get('sources', {}).get(k),
                        dispute=raw.get('disputes', {}).get(k), revision=raw.get('revision', 0),
                        official=official.get(k), published=published)
            results.append(item)
    return results


def review_queue(store, season, change=None):
    from scoring import BASE
    with store.tx():
        store.state(season)
        archived = store.archived(season)
        rows = [] if archived else items(store, season)
        if change:
            if archived or change.get('confirmed') is not True:
                raise ValueError('Active season and confirmation required')
            item = change.get('item')
            if item not in rows:
                raise ValueError('Stale review. Reload the queue.')
            key = (season, item['game'], item['player'])
            k = item['category']
            action = change.get('action')
            if k not in BASE or action not in ('remove','dismiss','confirm'):
                raise ValueError('Invalid review')
            values = read_row(store.db, key)
            if action == 'remove':
                correct(store.db, key, k, None, None, 'commissioner', False)
                if item['dispute']:
                    # Invalidate the revision-bound source choice without deleting its audit trail.
                    store.db.execute('UPDATE review_snapshot SET revision=revision+1 '
                                     'WHERE season=? AND game=? AND player=?', key)
                if item['override']['applied']:
                    baseline = item['provider']
                    if baseline is None or (k in TOUCHDOWNS and float(baseline)):
                        values.pop(k, None)
                    else:
                        values[k] = baseline
                    if values:
                        write_row(store.db, key, values)
                    else:
                        store.db.execute('DELETE FROM stat WHERE season=? AND game=? AND player=?',key)
            else:
                value = 0 if action == 'dismiss' else change.get('value')
                if value is None or (action == 'dismiss' and k not in TOUCHDOWNS):
                    raise ValueError('Enter a correction')
                original = item['observed'] if item['observed'] is not None else item['provider']
                if item['signals']:
                    original = json.dumps(item['signals'],sort_keys=True)
                applied = item['published']
                if applied and values and not read_row(store.db,key,True):
                    active = overrides(store.db,key)
                    write_row(store.db,key,{f:v for f,v in values.items() if f not in active},True)
                correct(store.db, key, k, value, original, 'commissioner:' + action, applied)
                if applied:
                    values[k] = value
                    write_row(store.db, key, values)
            rows = items(store, season)
        return dict(items=rows, count=sum(not r['override'] for r in rows), archived=archived)
