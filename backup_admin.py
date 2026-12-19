"""Commissioner-only snapshot helpers; no remote restore or path inputs."""
import os,re,tempfile
from pathlib import Path
from contextlib import contextmanager
from backup import copy_database

def backup_status(database):
    directory=os.environ.get('BT_BACKUP_DIR')
    files=[]
    if directory and Path(directory).is_dir():
        files=[p.stat() for p in Path(directory).iterdir() if re.fullmatch(r'competition-\d{8}T\d{6}Z-[0-9a-f]{8}\.db',p.name) and not p.is_symlink() and p.is_file()]
    return dict(automatic_configured=bool(directory),snapshot_count=len(files),latest_snapshot=max((p.st_mtime for p in files),default=None),retention=os.environ.get('BT_BACKUP_KEEP'),interval_seconds=os.environ.get('BT_BACKUP_INTERVAL','3600'),persistent_storage_verified=False,offsite_verified=False)

@contextmanager
def snapshot(database):
    with tempfile.TemporaryDirectory(prefix='bt-private-backup-') as tmp:
        path=Path(tmp)/'snapshot.db'
        copy_database(database,path)
        yield path
