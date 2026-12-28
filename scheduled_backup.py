"""One-shot backup for an external scheduler; optional bounded retention."""
import os,tempfile,argparse,datetime,uuid,re
from pathlib import Path
from backup import copy_database

def run(database,directory,keep=None):
    if keep is not None and (not isinstance(keep,int) or keep<2): raise ValueError("Keep at least two backups")
    directory=Path(directory).resolve()
    if Path(database).resolve().parent==directory: raise ValueError("Use a dedicated backup directory separate from the live database")
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    destination=directory/f'competition-{stamp}-{uuid.uuid4().hex[:8]}.db'
    # Publish only validated snapshots, without replacing an existing file.
    with tempfile.TemporaryDirectory(dir=directory,prefix=".bt-pending-") as tmp:
        pending=Path(tmp)/"snapshot.db"
        copy_database(database,pending)
        os.link(pending,destination)
    if keep is not None: prune(directory,keep,destination)
    return destination

def prune(directory,keep,newest):
    # Only snapshots created by this worker; never follow symlinks.
    files=[p for p in Path(directory).iterdir() if re.fullmatch(r'competition-\d{8}T\d{6}Z-[0-9a-f]{8}\.db',p.name) and not p.is_symlink() and p.is_file()]
    older=sorted((p for p in files if p!=newest),key=lambda p:(p.stat().st_mtime_ns,p.name),reverse=True)
    for p in older[keep-1:]: p.unlink()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('database');p.add_argument('directory');p.add_argument('--keep',type=int);a=p.parse_args();print(run(a.database,a.directory,a.keep))
