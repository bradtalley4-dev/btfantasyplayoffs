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


def initialize(db):
    """Install protection before either a review refresh or a scoring write."""
    db.executescript(SCHEMA)
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'stat' not in tables or 'stat_protection_migration' in tables:
        return
    # The marker, pins and approval metadata commit together. A second opener
    # must recheck the marker after obtaining the SQLite write lock.
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='stat_protection_migration'").fetchone():
            return
        db.execute('CREATE TABLE stat_protection_migration (completed REAL NOT NULL)')
        archived = {r[0] for r in db.execute('SELECT id FROM archive')} if 'archive' in tables else set()
        now = time.time()
        insert = '''INSERT INTO stat_override VALUES (?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(season,game,player,category) DO NOTHING'''
        if {'review_snapshot','review_decision'} <= tables:
            # Only the current revision was effective before upgrade. Older
            # revisions remain historical and must never resurrect a release.
            rows = db.execute('''SELECT d.season,d.game,d.player,d.category,d.value,d.at,r.payload
                FROM review_decision d JOIN review_snapshot r USING(season,game,player,revision)
                JOIN game g ON g.season=d.season AND g.id=d.game
                JOIN player p ON p.season=d.season AND p.id=d.player AND p.team IN (g.home,g.away)''')
            for season, game, player, field, value, at, payload in rows:
                if season in archived:
                    continue
                dispute = json.loads(payload)['disputes'][field]
                source = next((s for s in ('live','supplement') if dispute[s] == value), None)
                if source is None:
                    raise ValueError('Invalid legacy review decision')
                key = (season,game,player)
                # A review decision can differ from the official record.
                # Keep publication explicit, even after the migration.
                applied = read_row(db,key).get(field)
                matches = applied is not None and float(applied) == float(value)
                db.execute(insert, (*key,field,dispute['live'],value,'legacy:'+source,at,int(matches)))
        for season, game, player, raw in db.execute('SELECT season,game,player,values_json FROM stat'):
            if season in archived:
                continue
            key = (season,game,player)
            known = read_row(db,key,True)
            for field, value in json.loads(raw).items():
                if value is not None and field not in known:
                    db.execute(insert, (*key,field,None,str(value),'legacy:unknown',now,1))
        db.execute('INSERT INTO stat_protection_migration VALUES (?)',(now,))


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


def missing_observations(snapshot):
    # Forced fumbles are expected only from the postgame feed.
    from scoring import FORCED
    return {k for k,v in snapshot.get('values',{}).items()
            if snapshot['sources'][k]=='supplement' and v is not None and float(v)
            and k != FORCED and k not in TOUCHDOWNS and k not in snapshot['disputes']}


def import_values(db, key, values):
    """Only import known observations. Preserve published values while review is pending."""
    previous = read_row(db, key)
    active = overrides(db, key)
    write_row(db, key, values, True)
    result = dict(previous)
    from reconciliation_store import ReviewStore
    review = ReviewStore.__new__(ReviewStore)
    review.db = db
    snapshot = review.get(*key,raw=True) or {}
    blocked = set(snapshot.get('disputes',{})) | set(snapshot.get('candidates',{}))
    blocked.update(missing_observations(snapshot))
    for k, v in values.items():
        if k in active:
            if active[k]['applied']:
                result[k] = active[k]['value']
        elif k not in blocked and v is not None and not (k in TOUCHDOWNS and v):
            result[k] = v
    return result


def items(store, season):
    from reconciliation_store import ReviewStore
    from provisional import player_preview
    from reliability import annotate, delta
    db = store.db
    review = ReviewStore.__new__(ReviewStore)
    review.db = db
    keys = set()
    for table in ('review_snapshot', 'stat_override', 'stat_provider'):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            keys.update(db.execute(f'SELECT game,player FROM {table} WHERE season=?', (season,)))
    results = []
    rules = store.rules(season)
    for game, player in sorted(keys):
        key = (season, game, player)
        who = db.execute('''SELECT p.name,p.pos,g.round FROM player p JOIN game g ON p.season=g.season
                            AND p.team IN (g.home,g.away) WHERE p.season=? AND g.id=? AND p.id=?''', key).fetchone()
        if not who:
            continue
        name, pos, round_name = who
        active = overrides(db, key)
        provider = read_row(db, key, True)
        official = read_row(db, key)
        published = bool(provider) or bool(db.execute('SELECT 1 FROM stat WHERE season=? AND game=? AND player=?', key).fetchone())
        snap = review.get(*key)
        raw = review.get(*key, raw=True) if snap else {}
        # Positive independent evidence with no live observation requires review.
        missing_positive = missing_observations(raw)
        fields = set(active) | missing_positive
        if snap:
            check = player_preview(snap, pos, rules)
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
            item['missing_positive'] = k in missing_positive
            item['impact'] = delta(item['dispute'],rules[pos][k],round_name=='SB')
            pin = item['override']
            item['attention'] = not pin
            if pin:
                if pin['source'] == 'legacy:unknown':
                    # Count conflicting evidence once, even across repeated imports.
                    evidence = [item['observed'], *signals.values(), *(item['dispute'] or {}).values()]
                    if k in provider:
                        evidence.append(provider[k])
                    conflict = any(v is not None and float(v) != float(pin['value']) for v in evidence)
                    item['attention'] = bool(signals) or conflict or (k in provider and provider[k] is None)
                if pin['source'] in ('legacy:live','legacy:supplement'):
                    decision = db.execute("""SELECT reason FROM review_decision WHERE
                        season=? AND game=? AND player=? AND category=? AND at=?""",
                        (*key,k,pin['at'])).fetchone()
                    pin['reason'] = decision[0] if decision else None
                item['removal'] = removal_preview(item,rules[pos][k],round_name)
            results.append(item)
    from reliability import warnings
    alerts = warnings(db,season)
    grouped = {(a['game'],a['category']) for a in alerts if 'category' in a}
    for row in results:
        if (row['game'],row['category']) in grouped and row['attention'] and not (
                row['override'] or row['dispute'] or row['signals'] or row['official'] is not None
                or row['observation_source']=='retained'):
            row['grouped'] = True
    return annotate(results)


def removal_preview(item, weight, round_name):
    """Use the same replacement for the confirmation and the transactional write."""
    from decimal import Decimal
    if not item['override']['applied']:
        return dict(review_only=True, withdrawal=False)
    replacement = item['provider']
    if item['category'] in TOUCHDOWNS and replacement is not None and float(replacement):
        replacement = None
    current = item['official']
    points = Decimal(str(weight)) * Decimal(str(current))
    after = Decimal(0) if replacement is None else Decimal(str(weight)) * Decimal(str(replacement))
    delta = after - points
    return dict(review_only=False, withdrawal=replacement is None, replacement=replacement,
                points=str(points), after=str(after), standard=str(delta), power=str(delta*Decimal('1.25')),
                super_bowl=round_name=='SB')


def review_queue(store, season, change=None):
    from scoring import BASE
    with store.tx():
        store.state(season)
        archived = store.archived(season)
        rows = [] if archived else items(store, season)
        if change:
            if archived or change.get('confirmed') is not True:
                raise ValueError('Active season and confirmation required')
            if change.get('action')=='coverage':
                from reliability import acknowledge
                acknowledge(store.db,season,change.get('alert'),change.get('reason'))
                rows=items(store,season)
                change=None
        if change:
            item = change.get('item')
            if item not in rows:
                raise ValueError('Stale review. Reload the queue.')
            key = (season, item['game'], item['player'])
            k = item['category']
            action = change.get('action')
            if k not in store.rules(season)['QB'] or action not in ('remove','dismiss','confirm','live','supplement'):
                raise ValueError('Invalid review')
            values = read_row(store.db, key)
            if action == 'remove':
                if not item['override']:
                    raise ValueError('No active override')
                removal = item['removal']
                if removal['withdrawal'] and change.get('confirm_withdrawal') is not True:
                    raise ValueError('No eligible replacement. Confirm withdrawal separately.')
                correct(store.db, key, k, None, None, 'commissioner', False)
                if item['dispute']:
                    # Invalidate the revision-bound source choice without deleting its audit trail.
                    store.db.execute('UPDATE review_snapshot SET revision=revision+1 '
                                     'WHERE season=? AND game=? AND player=?', key)
                if (not item['override']['applied'] and item['override']['source'].startswith('legacy:')
                        and k in values and k not in read_row(store.db,key,True)):
                    # Releasing a preview decision must not quietly release a
                    # different pre-upgrade official value for the same field.
                    correct(store.db, key, k, float(values[k]), None, 'legacy:unknown', True)
                if item['override']['applied']:
                    baseline = removal['replacement']
                    if baseline is None:
                        provider = read_row(store.db,key,True)
                        if k not in provider:
                            provider[k] = None
                            write_row(store.db,key,provider,True)
                        values.pop(k, None)
                    else:
                        values[k] = baseline
                    if values:
                        write_row(store.db, key, values)
                    else:
                        store.db.execute('DELETE FROM stat WHERE season=? AND game=? AND player=?',key)
            else:
                value = 0 if action == 'dismiss' else change.get('value')
                if action in ('live','supplement'):
                    if not item['dispute'] or k in TOUCHDOWNS:
                        raise ValueError('Select a disputed source')
                    value = float(item['dispute'][action])
                if value is None or (action == 'dismiss' and k not in TOUCHDOWNS):
                    raise ValueError('Enter a correction')
                if item.get('related_touchdown') and value and change.get('checked_overlap') is not True:
                    raise ValueError('Verify both touchdown categories before confirming')
                original = item['observed'] if item['observed'] is not None else item['provider']
                if item['dispute']:
                    original = json.dumps(item['dispute'],sort_keys=True)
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
        from reliability import warnings
        alerts = [] if archived else warnings(store.db,season)
        return dict(items=rows, warnings=alerts,
                    count=len(alerts)+sum(r['attention'] and not r.get('grouped') for r in rows),
                    archived=archived)
