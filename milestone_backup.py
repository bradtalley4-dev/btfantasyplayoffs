"""Retryable, non-deleting milestone backups from a consistent snapshot."""
import sqlite3, time, tempfile, logging
from pathlib import Path
from contextlib import closing
from backup import copy_database


def candidates(db, now=None):
    now = time.time() if now is None else now
    for y, deadline, locked in db.execute('SELECT id,deadline,locked FROM season'):
        if not y.isdigit() or int(y)>time.gmtime(now).tm_year: continue
        if locked or deadline<=now:
            yield y, 'deadline', 'deadline'
        else: continue
        for rnd,n in [('WC',6),('DIV',4),('CONF',2),('SB',1)]:
            total, ready = db.execute('''SELECT count(*),count(CASE WHEN gs.status='final' AND gs.home_score IS NOT NULL AND gs.away_score IS NOT NULL AND gs.home_score<>gs.away_score AND EXISTS(SELECT 1 FROM stat s WHERE s.season=g.season AND s.game=g.id) THEN 1 END) FROM game g LEFT JOIN game_score gs ON gs.season=g.season AND gs.game=g.id WHERE g.season=? AND g.round=?''',(y,rnd)).fetchone()
            if total==ready==n: yield y, rnd, 'round'
        if db.execute("SELECT 1 FROM archive WHERE id=? AND source='native'",(y,)).fetchone(): yield y,'final','final'


def run(database, client, bucket, uploader):
    with closing(sqlite3.connect(database)) as live:
        live.execute('CREATE TABLE IF NOT EXISTS backup_milestone(season TEXT, milestone TEXT, remote_key TEXT NOT NULL, PRIMARY KEY(season,milestone))'); live.commit()
        with tempfile.TemporaryDirectory() as tmp:
            snap=Path(tmp)/'milestone.db'; copy_database(database,snap)
            with closing(sqlite3.connect(snap)) as db:
                pending=[(y,m,k) for y,m,k in candidates(db) if not db.execute('SELECT 1 FROM backup_milestone WHERE season=? AND milestone=?',(y,m)).fetchone()]
            for y,m,k in pending:
                try:
                    key=uploader(snap,client,bucket,prefix=f'bt-backups/{y}/{m}',milestone=k)
                    live.execute('INSERT OR IGNORE INTO backup_milestone VALUES (?,?,?)',(y,m,key)); live.commit()
                except Exception:
                    logging.error('Milestone backup failed; will retry')
