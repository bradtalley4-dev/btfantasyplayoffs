"""Fail-closed production startup and explicit offline initialization."""
import os, sqlite3, argparse
from pathlib import Path
from contextlib import closing
from lifecycle import LifecycleStore

REQUIRED={'season','team','player','invite','entry','participant_draft','audit','player_reference','scoring_config','game','stat','archive','game_score'}

def verify(path):
    path=Path(path)
    if not path.is_file() or path.is_symlink(): raise ValueError('Production database missing or unsafe; restore or initialize offline')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]: raise ValueError('Database integrity check failed')
        if db.execute('PRAGMA foreign_key_check').fetchone(): raise ValueError('Database foreign key check failed')
        if not REQUIRED <= {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}: raise ValueError('Database schema incomplete')
        if db.execute("SELECT 1 FROM season WHERE id='2099' UNION ALL SELECT 1 FROM player WHERE name LIKE 'Fictional %' LIMIT 1").fetchone(): raise ValueError('Fictional staging data prohibited')

def require_mount(root):
    """Path.is_mount can miss Linux bind mounts on the same filesystem."""
    if root.is_symlink():
        raise ValueError('Persistent mount path must not be a symlink')
    if not root.is_dir():
        raise ValueError(f'Persistent mount directory {root} is absent. Check Render Disks.')
    if root.is_mount():
        return
    # Field five is the mount point in this process's mount namespace.
    # The fixed production path /var/data needs no mountinfo unescaping.
    try:
        with open('/proc/self/mountinfo', 'rb') as mounts:
            for line in mounts:
                fields = line.split()
                if len(fields) > 5 and fields[4] == os.fsencode(root):
                    return
    except OSError as exc:
        raise ValueError(f'Cannot confirm persistent mount {root}. Mount list unavailable.') from exc
    raise ValueError(f'{root} exists but is not a mount point. Check Render Disks.')


def configure(env=os.environ):
    root=Path('/var/data')
    require_mount(root)
    path=root/'competition.db'
    if env.get('BT_DB',str(path))!=str(path): raise ValueError('Unexpected production database path')
    if env.get('BT_BACKUP_DIR',str(root/'backups'))!=str(root/'backups'): raise ValueError('Unexpected production backup path')
    verify(path)
    env.update(BT_DB=str(path),BT_BACKUP_DIR=str(root/'backups'),BT_DEMO='0')
    env.setdefault('BT_BACKUP_INTERVAL','3600'); env.setdefault('BT_BACKUP_KEEP','168')

def initialize(path):
    path=Path(path)
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    try:
        s=LifecycleStore(path); s.db.close(); verify(path)
    except BaseException:
        path.unlink(); raise

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['initialize','verify']); p.add_argument('path',type=Path); a=p.parse_args()
    (initialize if a.action=='initialize' else verify)(a.path); print('Database check passed')
