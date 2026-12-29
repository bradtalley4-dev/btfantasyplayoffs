"""Season-scoped participant features. No writes to entries or scoring tables."""
import csv
import json
import tempfile
import time
from decimal import Decimal
from pathlib import Path

from backend import digest
from identity import canonical

SCHEMA = """
CREATE TABLE IF NOT EXISTS injury_snapshot(season TEXT PRIMARY KEY REFERENCES season(id),payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS league_player(
 season TEXT, player TEXT, roster TEXT, report TEXT, override TEXT,
 updated REAL, override_at REAL, report_week INTEGER, weekly TEXT, imported REAL,
 PRIMARY KEY(season,player), FOREIGN KEY(season,player) REFERENCES player(season,id));
CREATE TABLE IF NOT EXISTS league_message(
 id INTEGER PRIMARY KEY, season TEXT REFERENCES season(id), channel TEXT, author TEXT,
 commissioner INTEGER, body TEXT, sent REAL, parent INTEGER, pinned INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS league_room ON league_message(season,channel,id);
CREATE TABLE IF NOT EXISTS league_reaction(
 message INTEGER REFERENCES league_message(id), actor TEXT, emoji TEXT,
 PRIMARY KEY(message,actor));
"""
RESERVE_CODES = ('IR-R','IR','SUS','PUP','NFI','RES')
CODES = RESERVE_CODES + ('INA','OUT','DOUB','QUES')
DESIGNATIONS = {'RESERVE':'RES','INJURED RESERVE':'IR','SUSPENDED':'SUS',
                'QUESTIONABLE':'QUES','DOUBTFUL':'DOUB','NON-FOOTBALL INJURY':'NFI',
                'PHYSICALLY UNABLE TO PERFORM':'PUP','ACTIVE':'','ACT':'',
                'INACTIVE':'INA','HEALTHY':'','':''}
PRACTICE = {'DEV','PS','PRA','PRACTICE SQUAD','PRACTICE_SQUAD','PSQ','PS-INJ'}


def designation(value):
    key=(value or '').strip().upper()
    return key if key in CODES else DESIGNATIONS.get(key,'UNK')


# Provisional cross-provider mappings. Leave unconfirmed reserve codes generic.
RESERVE_HINTS={'R01':'IR','R04':'PUP','R48':'IR-R'}


def roster_status(row):
    """Keep exclusion codes intact and require explicit evidence for reserve subtypes."""
    raw=row['status'].strip().upper()
    if raw not in ('RES','RESERVE'):
        return raw
    aliases={'INJ':'IR','INJURED':'IR','SUSP':'SUS','NON FOOTBALL INJURY':'NFI',
             'NON FOOTBALL ILLNESS':'NFI','NON FOOTBALL INJURY OR ILLNESS':'NFI'}
    matches=set()
    hint=RESERVE_HINTS.get((row.get('status_description_abbr') or '').strip().upper())
    if hint:
        matches.add(hint)
    for field in ('status_description_abbr','status_description'):
        detail=(row.get(field) or '').upper()
        for sep in '/-_:':
            detail=detail.replace(sep,' ')
        detail=' '.join(detail.split()).removeprefix('RESERVE ').removeprefix('RES ')
        code=aliases.get(detail,designation(detail))
        if code in RESERVE_CODES and code!='RES':
            matches.add(code)
    return matches.pop() if len(matches)==1 else 'RES'


def seed(db,season,players):
    now=time.time()
    db.executemany('INSERT INTO league_player(season,player,roster,updated,weekly,imported) VALUES (?,?,?,?,?,?)',
        [(season,p['id'],designation(p.get('status')),now if p.get('status') else None,
          json.dumps(p.get('weekly',[])),now if 'weekly' in p else None) for p in players])


def summaries(store, season, detail=False):
    import injuries
    live=injuries.snapshot(store,season).get('matches',{})
    now=time.time()
    rules=store.rules(season)
    result={}
    for pid,pos,roster,report,override,updated,week,raw,at in store.db.execute("""
        SELECT p.id,p.pos,l.roster,l.report,l.override,CASE WHEN l.override IS NULL THEN l.updated ELSE l.override_at END,l.report_week,l.weekly,l.imported
        FROM player p JOIN league_player l ON p.season=l.season AND p.id=l.player WHERE p.season=?""",(season,)):
        if report in ('OUT','DOUB','QUES') and (not updated or now-updated>=7*injuries.DAY):
            report=None
        use_report=override is None and roster not in RESERVE_CODES and bool(report)
        status=override if override is not None else (report if use_report else roster or '')
        item=dict(status=status,manual=override is not None,report_week=week if use_report else None,status_at=updated,research_at=at)
        source=live.get(pid)
        if override is None and source and now-source['at'] < (30 if source['status'] in injuries.RESERVES else 7)*injuries.DAY:
            item.update(status=source['status'],status_at=source['at'],report_week=None,injury_source='BALLDONTLIE')
            if detail:
                item['injury_comment']=source['comment']
        result[pid]=item
        if at is None:
            continue
        weekly=json.loads(raw)
        scores=[]
        for row in weekly:
            points=sum((Decimal(v)*Decimal(str(rules[pos][k])) for k,v in row['values'].items()),Decimal(0))
            row['points']=float(points) if row['values'] else None
            if row['points'] is not None:
                scores.append(points)
        item.update(partial=any(w['missing'] for w in weekly),reference_games=len(scores),reference_ppg=float(sum(scores)/len(scores)) if scores else None)
        if detail:
            item['weekly']=weekly
            item['weights']=rules[pos]
    return result


def set_status(store,season,pid,code):
    if code is not None and code not in ('',*CODES):
        raise ValueError('Invalid availability designation')
    with store.tx():
        if store.archived(season) or not store.db.execute(
                'SELECT 1 FROM player WHERE season=? AND id=?',(season,pid)).fetchone():
            raise ValueError('Select an active season player')
        now=time.time()
        store.db.execute("""INSERT INTO league_player(season,player,override,override_at) VALUES(?,?,?,?)
            ON CONFLICT(season,player) DO UPDATE SET override=excluded.override,override_at=excluded.override_at""",
            (season,pid,code,now))
        store.db.execute('INSERT INTO audit VALUES(?,?,?)',(season,now,json.dumps(
            dict(event='Availability override',player=pid,status=code))))


def refresh(store,season,kind,provider=None,*,automatic=False):
    if kind in ('injury-preview','injury-review','bdl-injuries'):
        import injuries
        return injuries.run(store,season,kind,provider,automatic)
    from pool_stats import enrich
    from updates import HTTPSProvider
    if not season.isascii() or not season.isdigit() or len(season)!=4 or store.archived(season):
        raise ValueError('Invalid active season')
    if automatic:
        store.check_invitation_open(season)
    players=store.pool(season)
    pool={p['id']:p for p in players}
    base='https://github.com/nflverse/nflverse-data/releases/download/'
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'data.csv'
        if kind=='research':
            (provider or HTTPSProvider(base+f'stats_player/stats_player_week_{season}.csv')).fetch(path)
            enrich(dict(season=season,week=18,players=players),path,scoring_rules=store.rules(season))
            updates={p['id']:json.dumps(p['weekly']) for p in players if p['weekly']}
        elif kind=='injuries':
            (provider or HTTPSProvider(base+f'injuries/injuries_{season}.csv')).fetch(path)
            with path.open(encoding='utf-8-sig',newline='') as stream:
                rows=[r for r in csv.DictReader(stream) if r['season']==season]
            week=max((int(r['week']) for r in rows),default=None)
            updates={}
            for row in rows:
                pid=row['gsis_id']
                if pid not in pool or int(row['week'])!=week or canonical(row['team'])!=canonical(pool[pid]['team']):
                    continue
                code=designation(row['report_status'])
                if code=='UNK' or (pid in updates and updates[pid]!=code):
                    raise ValueError('Unknown or conflicting injury reports. Review the source.')
                updates[pid]=code
        else:
            raise ValueError('Invalid refresh')
    if not updates:
        raise ValueError('No matching records. Existing information retained.')
    now=time.time()
    with store.tx():
        if store.archived(season):
            raise ValueError('Archived season')
        if automatic:
            store.check_invitation_open(season)
        for pid,value in updates.items():
            if kind=='research':
                store.db.execute("""INSERT INTO league_player(season,player,weekly,imported) VALUES(?,?,?,?)
                    ON CONFLICT(season,player) DO UPDATE SET weekly=excluded.weekly,imported=excluded.imported""",
                    (season,pid,value,now))
            else:
                store.db.execute("""INSERT INTO league_player(season,player,report,updated,report_week) VALUES(?,?,?,?,?)
                    ON CONFLICT(season,player) DO UPDATE SET report=excluded.report,updated=excluded.updated,report_week=excluded.report_week""",
                    (season,pid,value,now,week))
    return dict(updated=len(updates),retained=len(players)-len(updates),week=week if kind=='injuries' else None)


def chat(store,season,token,admin,data):
    channel=data.get('channel','general')
    action=data.get('action','read')
    reading=action in ('read','latest')
    db=store.db
    with db if reading else store.tx():
        if reading:
            db.execute('BEGIN')
        if not admin:
            row=db.execute('SELECT name FROM invite WHERE season=? AND token_hash=?',
                           (season,digest(token))).fetchone()
            if not token or not row:
                raise PermissionError('Open the private invitation for this season.')
        author='Commissioner' if admin else row[0]
        if channel not in ('general','announcements'):
            raise ValueError('Unknown room')
        store.state(season)
        archived=store.archived(season)
        if archived and not reading:
            raise ValueError('Archived chat is read-only')
        reader=digest('chat-reader:'+season+('admin' if admin else 'invite:'+author))
        if hasattr(store,'rehearsal_folder'):
            reader=digest('practice-reader:'+token)
        def latest():
            return dict(db.execute('SELECT channel,max(id) FROM league_message WHERE season=? AND body IS NOT NULL GROUP BY channel',(season,)))
        if action=='latest':
            return dict(reader=reader,latest=latest())
        room=(season,channel)
        mid=data.get('id')
        if action in ('pin','remove','react') or (action=='send' and mid is not None):
            if type(mid)!=int or not 0<mid<2**63 or not db.execute(
                    'SELECT 1 FROM league_message WHERE season=? AND channel=? AND id=? AND body IS NOT NULL',
                    (*room,mid)).fetchone():
                raise ValueError('Message unavailable')
        if action=='send':
            if not admin and channel=='announcements':
                raise PermissionError('Only the commissioner may post announcements')
            body=data.get('body')
            if not isinstance(body,str) or not body.strip() or len(body)>1500:
                raise ValueError('Enter 1–1500 characters')
            db.execute('INSERT INTO league_message(season,channel,author,commissioner,body,sent,parent) VALUES(?,?,?,?,?,?,?)',
                       (*room,author,int(admin),body.strip(),time.time(),mid))
        elif action in ('remove','pin'):
            if not admin:
                raise PermissionError('Commissioner required')
            if action=='remove':
                db.execute('UPDATE league_message SET body=NULL,pinned=0 WHERE id=?',(mid,))
                db.execute('DELETE FROM league_reaction WHERE message=?',(mid,))
            else:
                if db.execute('SELECT count(*) FROM league_message WHERE season=? AND channel=? AND pinned=1 AND id<>?',
                              (*room,mid)).fetchone()[0]>=10:
                    raise ValueError('Unpin a message first. Each room can have ten pins.')
                db.execute('UPDATE league_message SET pinned=1-pinned WHERE id=?',(mid,))
            db.execute('INSERT INTO audit VALUES(?,?,?)',(season,time.time(),json.dumps(dict(event=action,message=mid))))
        elif action=='react':
            emoji=data.get('emoji')
            if emoji not in ('👍','😂','🏈'):
                raise ValueError('Unknown reaction')
            actor='admin' if admin else digest(season+'|'+author.casefold())
            if not db.execute('DELETE FROM league_reaction WHERE message=? AND actor=? AND emoji=?',
                              (mid,actor,emoji)).rowcount:
                db.execute('INSERT OR REPLACE INTO league_reaction VALUES(?,?,?)',(mid,actor,emoji))
        elif action!='read':
            raise ValueError('Invalid chat action')
        before=data.get('before')
        if before is not None and (type(before)!=int or not 0<before<2**63):
            raise ValueError('Invalid cursor')
        # Page through ordinary posts independently of the pinned section.
        messages=[]
        for i,name,role,text,at,pin,parent,reply_name,reply_admin in db.execute("""SELECT m.id,m.author,m.commissioner,m.body,m.sent,m.pinned,p.body,p.author,p.commissioner
            FROM league_message m LEFT JOIN league_message p ON m.parent=p.id
            WHERE m.season=? AND m.channel=? AND m.body IS NOT NULL AND
            ((m.pinned=0 AND m.id<?) OR (m.pinned=1 AND ? IS NULL))
            ORDER BY m.pinned DESC,m.id DESC LIMIT 71""",(*room,before or 2**63-1,before)):
            counts=dict(db.execute('SELECT emoji,count(*) FROM league_reaction WHERE message=? GROUP BY emoji',(i,)))
            messages.append(dict(id=i,name=name,admin=bool(role),body=text,at=at,pinned=bool(pin),
                                 reply_name=('★ Commissioner' if reply_admin else reply_name) if parent else None,
                                 reply=parent[:110] if parent else None,reactions=counts))
        pinned=[m for m in messages if m['pinned']]
        posts=[m for m in messages if not m['pinned']]
        return dict(messages=pinned+posts[:60],cursor=posts[59]['id'] if len(posts)>60 else None,
                    latest=latest(),reader=reader,admin=admin,archived=archived)


def injury_loop(path,season,lock,kind="injuries"):
    """Optional availability check. Never opens, closes or submits entries."""
    import logging
    from lifecycle import LifecycleStore
    while True:
        if lock.acquire(blocking=False):
            try:
                store=LifecycleStore(path)
                try:
                    if store.archived(season):
                        return
                    if any(r['season']==season for r in store.catalog()):
                        try:
                            store.check_invitation_open(season)
                        except ValueError:
                            return
                        refresh(store,season,kind,automatic=True)
                finally:
                    store.db.close()
            except Exception as exc:
                logging.warning('Injury check failed (%s). Previous data retained.',type(exc).__name__)
            finally:
                lock.release()
        time.sleep(21600 if kind=="bdl-injuries" else 3600)


def historical_pool(**sources):
    """Build the staging preview without accessing the competition database."""
    from pool_draft import download_draft, DraftApproval
    from updates import HTTPSProvider
    sources.setdefault('stats_provider', HTTPSProvider(
        'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_2025.csv'))
    draft=DraftApproval().preview(download_draft(2025,18,scoring_year='2026',**sources))
    return draft


def historical_research(**sources):
    from lifecycle import LifecycleStore
    from backend import display_positions
    draft=historical_pool(**sources)
    store=LifecycleStore(':memory:')
    try:
        store.new_season('2026',time.time()+3600,draft['teams'],draft['players'])
        detail=summaries(store,'2026',True)
        players=[dict(id=p['id'],name=p['name'],team=p['team'],pos=p['pos'],positions=display_positions(p['id'],p['name'],p['pos']),**detail[p['id']])
                 for p in draft['players']]
        if not any(p.get('reference_games') for p in players):
            raise ValueError('No matching 2025 regular-season games')
        from collections import Counter
        excluded={p['id'] for p in draft['excluded_players']}
        counts=Counter()
        warnings=[]
        for warning in draft['warnings']:
            group='Excluded' if warning.get('id') in excluded else 'Review'
            label=warning.get('status') or warning['reason']
            counts[group+' · '+label]+=1
            warnings.append(dict(group=group,reason=label,name=warning.get('name'),team=warning.get('team'),id=warning.get('id')))
        from scoring import FORCED
        coverage=dict(missing=0,zero=0,positive=0)
        for player in players:
            for week in player['weekly']:
                value=week['values'].get(FORCED)
                coverage['missing' if value is None else 'positive' if Decimal(value) else 'zero']+=1
        return dict(players=players,forced_coverage=coverage,warnings=len(draft['warnings']),warning_counts=counts,warning_rows=warnings)
    finally:
        store.db.close()
