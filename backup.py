"""Offline restore and consistent SQLite backup; destination must not exist."""
import argparse, os, sqlite3
from contextlib import closing
from pathlib import Path

def copy_database(source,destination):
    source,destination=Path(source).resolve(),Path(destination).resolve()
    if not source.is_file(): raise FileNotFoundError(source)
    if source==destination: raise ValueError('Source and destination must differ')
    fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]: raise ValueError('Integrity check failed')
            if dst.execute('PRAGMA foreign_key_check').fetchone(): raise ValueError('Foreign key check failed')
    except BaseException:
        destination.unlink(missing_ok=True); raise

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('source'); p.add_argument('destination'); a=p.parse_args(); copy_database(a.source,a.destination)
