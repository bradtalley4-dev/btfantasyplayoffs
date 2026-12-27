"""Current NFL availability. Independent of scoring and entry selections."""
from collections import defaultdict, Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import time

from backend import player_positions
from identity import canonical
from provider_diagnostic import normalize_position
from provider_workflow import name_key, suffix_key

CODES = {'IR':'IR','IR-R':'IR-R','PUP-R':'PUP','NFI-R':'NFI',
         'Out':'OUT','Doubtful':'DOUB','Questionable':'QUES','Suspended':'SUS'}
RESERVES = {'IR','IR-R','NFI','PUP','SUS'}
DAY = 86400


def current_season(now):
    dt = datetime.fromtimestamp(now, timezone.utc)
    return str(dt.year - (dt.month < 3))


def fetch(client):
    params = {'per_page':100}
    rows, seen = [], set()
    for _ in range(30):
        page = client.page(dict(params), 'player_injuries')
        if not page['data']:
            raise ValueError('Empty injury page. Previous information retained.')
        for row in page['data']:
            player = row['player']
            if (not isinstance(row['status'],str) or not isinstance(row.get('comment') or '',str)
                    or not isinstance(row.get('date') or '',str)
                    or not all(isinstance(player.get(k),str) and player[k].strip()
                               for k in ('first_name','last_name'))
                    or not player['team']['abbreviation'].strip()):
                raise ValueError('Incomplete player report')
        rows.extend(page['data'])
        cursor = page['meta'].get('next_cursor')
        if cursor is None:
            return rows
        if type(cursor) is not int or cursor <= 0 or cursor in seen:
            raise ValueError('Invalid injury pagination')
        seen.add(cursor)
        params['cursor'] = cursor
    raise ValueError('Incomplete injury download')


def latest_pool(year, provider=None):
    from updates import HTTPSProvider
    from pool_draft import rows, roster_status, POSITIONS
    source = provider or HTTPSProvider(
        f'https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_{year}.csv')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'roster.csv'
        source.fetch(path)
        records = rows(path, {'season','week','gsis_id','full_name','team','position','status'})
    weeks = [int(r['week']) for r in records if r['season']==year and r['week'].isdigit()]
    if not weeks:
        raise ValueError('No current roster week available')
    week = max(weeks)
    pool = []
    for r in records:
        if r['season']!=year or r['week']!=str(week) or not r['gsis_id']:
            continue
        pos = POSITIONS.get(r['position'])
        if pos:
            pool.append(dict(id=r['gsis_id'],name=r['full_name'],team=r['team'],
                             positions=player_positions(r['full_name'],pos),roster=roster_status(r),
                             reserve_code=(r.get('status_description_abbr') or '').strip()
                             if r['status'].strip().upper()=='RES' else ''))
    return pool, week


def report_time(value):
    try:
        dt = datetime.fromisoformat(value.replace('Z','+00:00'))
        return dt.timestamp() if dt.tzinfo else None
    except (AttributeError,ValueError,OverflowError):
        return None


def evaluate(pool, rows, approved, now):
    index = defaultdict(list)
    for p in pool:
        index[canonical(p['team']),suffix_key(p['name'])].append(p)
    teams = {k[0] for k in index}
    claimed = {v:k for k,v in approved.items()}
    ids = Counter(str(r['player']['id']) for r in rows)
    candidates = defaultdict(list)
    review, accepted, excluded, expired, confirmed = [], {}, [], [], []
    for r in rows:
        p = r['player']
        team = canonical(p['team']['abbreviation'])
        pos = normalize_position(p.get('position_abbreviation'))
        name = (p['first_name']+' '+p['last_name']).strip()
        external = str(p['id'])
        item = dict(name=name,team=team,external=external,raw=r['status'],date=r.get('date'))
        if team not in teams or p.get('position_abbreviation') in ('K','P','OT','OL','OG','C','G','LS','T'):
            excluded.append(dict(item,reason='Team or position outside pool'))
            continue
        code = CODES.get(item['raw'])
        at = report_time(item['date'])
        if code and code not in RESERVES and at is not None and now-at >= 7*DAY:
            expired.append(dict(item,reason='Temporary report at least seven days old'))
            continue
        base = suffix_key(name)
        matches = index.get((team,base),[])
        if not matches and external not in approved:
            excluded.append(dict(item,reason='No roster name on this team'))
            continue
        if not base or len(matches)!=1:
            review.append(dict(item,group='identity',reason='Ambiguous name or conflicting approved team'))
            continue
        candidates[matches[0]['id']].append((item,matches[0],pos,code,at,r.get('comment')))
    for pid, group in candidates.items():
        for item,p,pos,code,at,comment in group:
            ext = item['external']
            base = suffix_key(item['name'])
            names = {name_key(item['name']),name_key(p['name'])}
            roster = p.get('roster')
            if p.get('reserve_code'):
                item['reserve_code'] = p['reserve_code']
            if len(group)!=1 or ids[ext]!=1 or not ext.isdigit() or approved.get(ext,pid)!=pid or claimed.get(pid,ext)!=ext:
                review.append(dict(item,group='identity',reason='Conflicting player identity'))
                continue
            if len(names)>1 and base not in names:
                review.append(dict(item,group='identity',reason='Conflicting name suffixes'))
                continue
            if pos not in p['positions'] and {pos,*p['positions']}!={'DL','LB'}:
                review.append(dict(item,group='identity',reason='Incompatible positions'))
                continue
            if not code:
                review.append(dict(item,reason='Unknown designation'))
            elif at is None or at>now:
                review.append(dict(item,reason='Missing or future report date'))
            elif roster in RESERVES | {'RES'} and roster!=code and not (
                    roster=='RES' and code in RESERVES or {roster,code}=={'IR','IR-R'}):
                review.append(dict(item,reason='Conflicts with roster '+roster))
            elif now-at >= 30*DAY:
                # The roster confirms reserve membership only, never a stale subtype.
                if roster in RESERVES | {'RES'}:
                    confirmed.append(dict(item,reason='Roster only · '+roster+' · older report withheld'))
                else:
                    review.append(dict(item,reason='Older reserve report without roster confirmation'))
            else:
                method = []
                if len(names)>1:
                    method.append('Suffix omitted')
                if pos not in p['positions']:
                    method.append('DL/LB position difference')
                accepted[pid] = dict(item,status=code,at=at,comment=(comment or '')[:1500],
                                     method=' · '.join(method),roster_name=p['name'])
    codes = defaultdict(Counter)
    for p in pool:
        if p.get('reserve_code'):
            codes[p['reserve_code']]['roster'] += 1
    for label,items in [('recent',accepted.values()),('older',confirmed),('review',review)]:
        for item in items:
            if item.get('reserve_code'):
                codes[item['reserve_code']][label+' · '+item['raw']] += 1
    return dict(reserve_codes=dict(codes),records=len(rows),skipped=len(excluded),outside=excluded,expired=expired,
                confirmed=confirmed,review=review,matches=accepted,checked=now)


def snapshot(store, season):
    row = store.db.execute('SELECT payload FROM injury_snapshot WHERE season=?',(season,)).fetchone()
    return json.loads(row[0]) if row else {}


def run(store, season, action, client=None, automatic=False, roster_provider=None):
    from bdl_adapter import Client
    now = time.time()
    year = current_season(now)
    preview = action=='injury-preview'
    if action=='injury-review':
        return snapshot(store,season)
    if not preview:
        if season!=year or store.archived(season):
            raise ValueError('Live injuries require the current NFL season')
        if automatic:
            store.check_invitation_open(season)
    try:
        rows = fetch(client or Client(rpm=30))
        week = None
        if preview:
            pool,week = latest_pool(year,roster_provider)
        else:
            pool = store.pool(season)
            roster = dict(store.db.execute('SELECT player,roster FROM league_player WHERE season=?',(season,)))
            for p in pool:
                p['roster'] = roster.get(p['id'])
        approved = {}
        if store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_identity'").fetchone():
            approved = dict(store.db.execute("SELECT external_id,reference_id FROM reviewed_identity WHERE provider='bdl'"))
        result = evaluate(pool,rows,approved,now)
    except (RuntimeError,KeyError,TypeError,AttributeError,ValueError,OSError) as exc:
        raise ValueError('Injury or roster download failed validation. Previous data retained.') from exc
    result.update(year=year,week=week,preview=preview)
    if not preview:
        with store.tx():
            if store.archived(season):
                raise ValueError('Archived season')
            if automatic:
                store.check_invitation_open(season)
            prior = snapshot(store,season)
            if not result['matches'] or prior.get('checked',0)>now:
                raise ValueError('No reliable matches or newer snapshot already saved')
            for pid,old in prior.get('matches',{}).items():
                new = result['matches'].get(pid)
                if new and new['at'] < old['at']:
                    result['review'].append(dict(new,reason='Older than saved report'))
                    result['matches'][pid] = old
                elif not new:
                    result.setdefault('fallback',[]).append(dict(old,reason='No current match. Roster fallback applied'))
            store.db.execute('INSERT OR REPLACE INTO injury_snapshot VALUES (?,?)',(season,json.dumps(result)))
    return result
