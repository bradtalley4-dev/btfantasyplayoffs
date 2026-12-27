"""Staging-only regular season recorder. No competition store or scoring writes."""
from contextlib import closing, contextmanager
from pathlib import Path
import json
import logging
import threading
import rehearsal_verify
import sqlite3
import time
import zlib

from bdl_adapter import Client
from live_sample import discover
from forced_audit import coverage
from scoring import FORCED
from reliability import unavailable
from stat_controls import TOUCHDOWNS

INTERVAL = 300
POSTGAME = 12 * 3600
LIMIT = 48 * 3600


def final(status):
    return str(status).strip().lower() in ('final', 'final/ot')


def find(client, year, week, gid):
    games = discover(year, week, client)['games']
    return next((g for g in games if g['id'] == gid), None)


def analyze(rows, previous):
    players = {}
    alerts = []
    changes = []
    missing = {}
    for row in rows:
        pid = row['player_id']
        if pid in players or not pid.isdigit():
            raise ValueError('Invalid player')
        values = {FORCED:None, **row['stats'], **row['candidate_components']}
        for field, value in values.items():
            if value is None:
                missing[field] = missing.get(field, 0) + 1
        players[pid] = dict(name=row['player_name'], team=row['team'],
                            position=row['position'], values=values)
        signals = {k:v for fields in TOUCHDOWNS.values() for k in fields
                   if (v:=values.get(k)) is not None and float(v)}
        if signals:
            alerts.append(dict(player=pid, signals=signals, possible_overlap=len(signals)>1))
        if pid in previous:
            old = previous[pid]['values']
            for k,v in values.items():
                if old.get(k) != v:
                    changes.append([pid,k,old.get(k),v])
    return dict(players=players, forced_coverage=coverage(rows), missing_counts=missing, missing_categories=unavailable(rows),
                touchdowns=alerts, changes=changes, added=sorted(players.keys()-previous.keys()),
                disappeared=sorted(previous.keys()-players.keys()))


class Recorder:
    def __init__(self, competition):
        self.path = Path(str(competition)+'.rehearsal.db')

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                yield db

    def start(self, year, week, gid, *, client=None):
        if type(year)!=int or type(week)!=int or not 1<=week<=18 or not isinstance(gid,str) or not gid.isdigit():
            raise ValueError('Select a regular season game')
        try:
            game = find(client or Client(), year, week, gid)
        except Exception:
            raise ValueError('Could not verify schedule. Check provider setup and retry.') from None
        if not game or final(game.get('status')):
            raise ValueError('Select an upcoming or live game')
        now = int(time.time())
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS session(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, year INTEGER, week INTEGER,
                    game TEXT, started INTEGER, due INTEGER, deadline INTEGER,
                    final_at INTEGER, state TEXT);
                CREATE TABLE IF NOT EXISTS sample(
                    session INTEGER REFERENCES session(id) ON DELETE CASCADE,
                    at INTEGER, records INTEGER, error TEXT, payload BLOB,
                    PRIMARY KEY(session,at));
            """)
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM session WHERE state='running'").fetchone():
                raise ValueError('A rehearsal is already running')
            db.execute("""INSERT INTO session(year,week,game,started,due,deadline,state)
                          VALUES (?,?,?,?,?,?,'running')""",
                       (year,week,json.dumps(game),now,now,now+LIMIT))
            db.execute('DELETE FROM session WHERE id NOT IN (SELECT id FROM session ORDER BY id DESC LIMIT 5)')

    def stop(self, sid):
        with self.connection() as db:
            if not db.execute("UPDATE session SET state='stopped' WHERE id=? AND state='running'",(sid,)).rowcount:
                raise ValueError('Refresh rehearsal status')

    def status(self):
        if not self.path.exists():
            return []
        with self.connection() as db:
            result = []
            for row in db.execute('SELECT * FROM session ORDER BY id DESC'):
                sid = row['id']
                stats = db.execute("""SELECT count(*) AS attempts,count(error) AS errors,
                    max(at) AS last_attempt,max(CASE WHEN records>0 THEN at END) AS last_data
                    FROM sample WHERE session=?""",(sid,)).fetchone()
                session = dict(row)
                session['matchup'] = json.loads(session.pop('game'))
                result.append(dict(session, verification=rehearsal_verify.status(db,sid), **stats))
            return result

    def tick(self, client=None):
        if not self.path.exists():
            return
        now = int(time.time())
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute("SELECT * FROM session WHERE state='running'").fetchone()
            if not job:
                return
            sid = job['id']
            if now>=job['deadline']:
                db.execute("UPDATE session SET state='complete' WHERE id=?",(sid,))
                return
            if now<job['due']:
                return
            # Claim before network I/O. A restarted process can resume at the next slot.
            due = job['due'] + ((now-job['due'])//INTERVAL+1)*INTERVAL
            db.execute('UPDATE session SET due=? WHERE id=?',(due,sid))
            last = db.execute("""SELECT payload FROM sample WHERE session=? AND records>0
                                 ORDER BY at DESC LIMIT 1""",(sid,)).fetchone()
        previous = json.loads(zlib.decompress(last[0]))['players'] if last else {}
        game = json.loads(job['game'])
        update = None
        errors = []
        sample = {}
        try:
            client = client or Client()
            update = find(client,job['year'],job['week'],game['id'])
            if not update or any(update[k]!=game[k] for k in ('home','away')):
                return self.save(job,now,due,None,{},['matchup unavailable'])
        except Exception:
            errors.append('schedule request failed')
        try:
            rows = client.game_stats(game['id'])
            if any(r['game_id']!=game['id'] or r['team'] not in (game['home'],game['away']) for r in rows):
                raise ValueError('Unexpected stats')
            sample = analyze(rows,previous)
        except Exception:
            errors.append('statistics request or validation failed')
        self.save(job,now,due,update,sample,errors)

    def save(self, job, now, due, update, sample, errors):
        sid = job['id']
        final_at = job['final_at']
        if update and final(update['status']) and final_at is None:
            final_at = now
        deadline = min(job['deadline'],final_at+POSTGAME) if final_at else job['deadline']
        payload = zlib.compress(json.dumps(dict(sample,game=update),separators=(',',':')).encode())
        with self.connection() as db:
            # Ignore replies arriving after stop or a newer request.
            if db.execute("""UPDATE session SET game=?,deadline=?,final_at=?
                          WHERE id=? AND state='running' AND due=?""",
                          (json.dumps(update) if update else job['game'],deadline,final_at,sid,due)).rowcount:
                db.execute('INSERT INTO sample VALUES (?,?,?,?,?)',
                           (sid,now,len(sample.get('players',{})),', '.join(errors) or None,payload))

    def download(self, sid, handler):
        # Stream one snapshot at a time to bound memory use on small instances.
        with self.connection() as db:
            db.execute('BEGIN')
            row = db.execute('SELECT * FROM session WHERE id=?',(sid,)).fetchone()
            if not row:
                raise ValueError('Report unavailable')
            handler.send_response(200)
            handler.send_header('Content-Type','application/json')
            handler.send_header('Content-Disposition',f'attachment; filename="rehearsal-{sid}.json"')
            handler.send_header('Cache-Control','no-store')
            handler.send_header('Connection','close')
            handler.end_headers()
            handler.close_connection=True
            write=handler.wfile.write
            header=dict(row,verification=rehearsal_verify.status(db,sid),game=json.loads(row['game']),official=False,interval_seconds=INTERVAL,
                        format_version=1,
                        player_updates='Apply player_updates by ID and remove disappeared IDs. Empty or failed samples do not advance the baseline.',
                        timestamps='UTC Unix seconds',changes=['player_id','field','before','after'])
            write(json.dumps(header)[:-1].encode()+b',"samples":[')
            previous = {}
            for i,s in enumerate(db.execute('SELECT * FROM sample WHERE session=? ORDER BY at',(sid,))):
                if i:
                    write(b',')
                write(json.dumps(dict(at=s['at'],records=s['records'],error=s['error']))[:-1].encode())
                snapshot = json.loads(zlib.decompress(s['payload']))
                players = snapshot.pop('players', {})
                if players:
                    snapshot['player_updates'] = {pid:row for pid,row in players.items()
                                                  if row != previous.get(pid)}
                    previous = players
                else:
                    snapshot['player_updates'] = {}
                    snapshot['disappeared'] = []
                write(b',"snapshot":'+json.dumps(snapshot,separators=(',',':')).encode()+b'}')
            write(b']}')


def loop(database, stop):
    recorder = Recorder(database)
    threading.Thread(target=rehearsal_verify.loop,args=(recorder,stop),daemon=True).start()
    while not stop.is_set():
        try:
            recorder.tick()
        except Exception:
            logging.warning('Rehearsal storage or collection unavailable')
        stop.wait(5)
