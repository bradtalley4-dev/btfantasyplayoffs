"""Opt-in same-instance backup worker and read-only feed diagnostics."""
import csv, tempfile, threading, logging, argparse, json
from pathlib import Path
from scheduled_backup import run
from updates import HTTPSProvider
from scoring import BASE

def backup_loop(database, directory, interval, stop):
    while not stop.is_set():
        try:
            path=run(database,directory)
            logging.info('Backup complete: %s',path.name)
        except Exception:
            logging.exception('Backup failed')
        if stop.wait(interval): break

def start(database,directory,interval):
    if interval<900: raise ValueError('Backup interval must be at least 900 seconds')
    stop=threading.Event()
    worker=threading.Thread(target=backup_loop,args=(database,directory,interval,stop),daemon=True)
    worker.start()
    return stop,worker

def inspect_feed(provider,kind):
    required=({'season','game_type','week','away_team','home_team','away_score','home_score','game_id','result'} if kind=='schedule' else set(BASE)|{'season','season_type','week','game_id','player_id','team','opponent_team'})
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'feed.csv'; provider.fetch(path)
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f); missing=sorted(required-set(reader.fieldnames or [])); rows=sum(1 for _ in reader)
        return {'kind':kind,'rows':rows,'missing_columns':missing,'schema_ok':not missing and rows>0,'coverage_verified':False}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('kind',choices=['schedule','stats']);p.add_argument('url');a=p.parse_args()
    result=inspect_feed(HTTPSProvider(a.url),a.kind);print(json.dumps(result));raise SystemExit(0 if result['schema_ok'] else 1)
