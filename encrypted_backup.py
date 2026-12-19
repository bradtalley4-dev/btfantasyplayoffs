"""Create authenticated encrypted snapshots for independent storage; never overwrite."""
import argparse, os, tempfile
from pathlib import Path
from cryptography.fernet import Fernet
from backup import copy_database

def cipher():
    return Fernet(os.environ['BT_BACKUP_KEY'].encode('ascii'))

def write_new(path, data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
    except BaseException:
        Path(path).unlink(missing_ok=True); raise

def encrypt(source,destination):
    c=cipher()
    with tempfile.TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/'snapshot.db'
        copy_database(source,snapshot)
        data=snapshot.read_bytes()
        token=c.encrypt(data)
        if c.decrypt(token)!=data: raise ValueError('Encryption verification failed')
        write_new(destination,token)

def restore(source,destination):
    data=cipher().decrypt(Path(source).read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/'snapshot.db'
        write_new(snapshot,data)
        copy_database(snapshot,destination)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['encrypt','restore']); p.add_argument('source'); p.add_argument('destination'); a=p.parse_args()
    {'encrypt':encrypt,'restore':restore}[a.action](a.source,a.destination)
