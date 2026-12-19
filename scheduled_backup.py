"""One-shot backup for an external scheduler; no automatic deletion."""
import argparse,datetime,uuid
from pathlib import Path
from backup import copy_database

def run(database,directory):
    directory=Path(directory);directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    destination=directory/f'competition-{stamp}-{uuid.uuid4().hex[:8]}.db'
    copy_database(database,destination)
    return destination

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('database');p.add_argument('directory');a=p.parse_args();print(run(a.database,a.directory))
