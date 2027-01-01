"""Staging rehearsal only. All timing and comparison evidence stays in the recorder."""
import csv
import json
import logging
import tempfile
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from identity import canonical
from provider_diagnostic import number
from provider_workflow import suffix_key
from reliability import alias_suggestions
from scoring import BASE, FORCED
from stat_controls import RECOVERY, recovery
from updates import HTTPSProvider

INTERVAL = 15 * 60


def compare(job, players, source=None):
    game = json.loads(job['game'])
    teams = tuple(canonical(game[k]) for k in ('away','home'))
    year, week = str(job['year']), str(job['week'])
    source = source or HTTPSProvider(
        f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'weekly.csv'
        source.fetch(path)
        with path.open(encoding='utf-8-sig',newline='') as stream:
            reader = csv.DictReader(stream)
            if not {'season','season_type','week','game_id','team','player_display_name','player_id',FORCED} <= set(reader.fieldnames or []):
                raise ValueError('Unexpected weekly file')
            rows = [r for r in reader if (r['season'],r['season_type'],r['week'])==(year,'REG',week)
                    and tuple(map(canonical,r['game_id'].split('_')[-2:]))==teams]
    if not rows:
        return dict(state='Waiting for matchup')
    if len({r['game_id'] for r in rows})!=1 or len({r['player_id'] for r in rows})!=len(rows) or any(not r['player_id'] for r in rows):
        raise ValueError('Ambiguous game or player')
    if {canonical(r['team']) for r in rows}!=set(teams):
        return dict(state='Waiting for both teams')
    index = defaultdict(list)
    for pid,p in players.items():
        index[canonical(p['team']),suffix_key(p['name'])].append(pid)
    names = Counter((canonical(r['team']),suffix_key(r['player_display_name'])) for r in rows)
    matched = compared = missing = forces = 0
    # Check surname uniqueness against the entire game, including exact matches.
    game_id = rows[0]['game_id']
    live_rows = [dict(game_id=game_id, team=p['team'], player=p['name'], player_id=pid)
                 for pid,p in players.items()]
    refs = [dict(game=game_id, team=r['team'], player=r['player_display_name'],
                 reference_id=r['player_id']) for r in rows]
    aliases = {a['reference_id']:a for a in alias_suggestions(live_rows,refs,{game_id:game_id},{})
               if suffix_key(a['provider_name'])[:1] == suffix_key(a['reference_name'])[:1]}
    differences, identities = [], []
    used = set()
    for r in rows:
        k = canonical(r['team']),suffix_key(r['player_display_name'])
        candidates = index.get(k,[])
        unique = bool(k[1]) and len(candidates)==names[k]==1
        matched += unique
        alias = aliases.get(r['player_id']) if not candidates and names[k] == 1 else None
        if alias and (k[0],suffix_key(alias['provider_name'])) in names:
            alias = None
        pid = candidates[0] if unique else alias['provider_id'] if alias else None
        if pid is not None:
            used.add(pid)
        values = players[pid]['values'] if pid is not None else {}
        if not unique:
            issue = dict(team=r['team'], reference_name=r['player_display_name'],
                         reference_id=r['player_id'], provider_id=pid,
                         provider_name=alias['provider_name'] if alias else None,
                         evidence=[])
            identities.append(issue)
        for field in (*BASE,FORCED):
            ref = recovery(r) if field==RECOVERY else number(r.get(field))
            live = number(values.get(field))
            if field==FORCED:
                if ref is not None and (ref<0 or ref!=ref.to_integral_value()):
                    raise ValueError('Invalid forced fumbles')
                missing += ref is None
                forces += int(ref or 0)
            if not unique:
                if live or ref:
                    issue['evidence'].append(dict(field=field,
                        live=str(live) if live is not None else None,
                        reference=str(ref) if ref is not None else None))
                continue
            if live is not None and ref is not None:
                compared += 1
            if live!=ref and (live or ref):
                differences.append(dict(player=r['player_display_name'],team=r['team'],field=field,
                                        live=str(live) if live is not None else None,
                                        reference=str(ref) if ref is not None else None))
    return dict(state='Comparison available' if compared else 'Reference only',records=len(rows),
                identities=identities,
                live_only=[p for p in live_rows if p['player_id'] not in used],
                matched=matched,live_records=len(players),compared=compared,missing=missing,
                forces=forces,differences=differences)


def status(db,sid):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='postgame_check'").fetchone():
        return None
    row = db.execute('SELECT * FROM postgame_check WHERE session=?',(sid,)).fetchone()
    if row:
        return dict(attempts=row['attempts'],last=row['last'],first=row['first'],due=row['due'],
                    state=row['state'],report=json.loads(row['report']) if row['report'] else None)


def check(recorder,source=None):
    if not recorder.path.exists():
        return
    now = int(time.time())
    with recorder.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        job = db.execute("""SELECT * FROM session WHERE state='running'
                          AND final_at IS NOT NULL AND deadline>?""",(now,)).fetchone()
        if not job:
            return
        sid = job['id']
        db.execute("""CREATE TABLE IF NOT EXISTS postgame_check(
            session INTEGER PRIMARY KEY REFERENCES session(id) ON DELETE CASCADE,
            attempts INTEGER DEFAULT 0, last INTEGER, first INTEGER, due INTEGER,
            state TEXT, report TEXT)""")
        db.execute('INSERT OR IGNORE INTO postgame_check(session,due) VALUES (?,?)',(sid,now))
        if not db.execute("""UPDATE postgame_check SET attempts=attempts+1,last=?,due=?,state='Checking'
                             WHERE session=? AND due<=?""",(now,now+INTERVAL,sid,now)).rowcount:
            return
        sample = db.execute("""SELECT at,payload FROM sample WHERE session=? AND records>0 AND at>=?
                               ORDER BY at DESC LIMIT 1""",(sid,job['final_at'])).fetchone()
    try:
        players = json.loads(zlib.decompress(sample['payload']))['players'] if sample else {}
        result = compare(job,players,source)
    except Exception:
        result = dict(state='Download or validation failed')
    observed = int(time.time()) if result.get('records') else None
    saved = json.dumps(dict(result,observed=observed,sample=sample['at'] if sample else None)) if observed else None
    with recorder.connection() as db:
        db.execute("""UPDATE postgame_check SET first=coalesce(first,?),state=?,report=coalesce(?,report)
                      WHERE session=? AND last=? AND EXISTS(
                      SELECT 1 FROM session WHERE id=? AND state='running')""",
                   (observed,result['state'],saved,sid,now,sid))


def loop(recorder,stop):
    while not stop.is_set():
        try:
            check(recorder)
        except Exception:
            logging.warning('Rehearsal verification unavailable')
        stop.wait(30)


def recheck(recorder, sid, source=None):
    # Use a fixed postgame sample. Don't overwrite the original observations.
    if not recorder.path.exists():
        raise ValueError('No saved rehearsal')
    with recorder.connection() as db:
        job = db.execute("SELECT * FROM session WHERE id=? AND state IN ('complete','stopped') AND final_at IS NOT NULL", (sid,)).fetchone()
        if not job:
            raise ValueError('Choose a finished rehearsal with a final score')
        sample = db.execute('SELECT at,payload FROM sample WHERE session=? AND records>0 AND at>=? ORDER BY at DESC LIMIT 1',
                            (sid,job['final_at'])).fetchone()
    if not sample:
        raise ValueError('No saved postgame player data')
    try:
        result = compare(job,json.loads(zlib.decompress(sample['payload']))['players'],source)
    except Exception:
        raise ValueError('Could not retrieve or validate the weekly nflverse file') from None
    return dict(result, sample=sample['at'], observed=int(time.time()))
