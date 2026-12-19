"""Opt-in postgame statistics worker. Single-host lock; no live/finality claims."""
import argparse, fcntl, json, logging, threading
from pathlib import Path
from lifecycle import LifecycleStore
from updates import HTTPSProvider, poll

def refresh(database, season, provider=None):
    if not isinstance(season,str) or len(season)!=4 or not season.isascii() or not season.isdigit():
        raise ValueError('Explicit four-digit NFL season required')
    provider = provider or HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{season}.csv')
    with open(str(Path(database).resolve())+'.update.lock','a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return {'busy':True}
        s=LifecycleStore(database)
        try:
            if s.archived(season): return {'archived':True}
            if not s.state(season)[1]: return {'waiting_for_lock':True}
            return poll(s,season,provider,partial=True)
        finally: s.db.close()

def refresh_schedule(database,season,provider=None):
    import tempfile
    from nflverse import schedule
    provider=provider or HTTPSProvider('https://github.com/nflverse/nfldata/raw/master/data/games.csv')
    with open(str(Path(database).resolve())+'.update.lock','a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return {'busy':True}
        s=LifecycleStore(database)
        try:
            if s.archived(season): return {'archived':True}
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/'schedule.csv'; provider.fetch(path)
                return schedule(s,season,path,trust_results=False,report_results=True)
        finally: s.db.close()

def schedule_loop(database,season,interval,stop):
    while not stop.is_set():
        try:
            result=refresh_schedule(database,season)
            logging.info('Schedule refresh: %s',json.dumps(result))
            if result.get('archived'): return
        except Exception: logging.exception('Schedule refresh failed; retry on next interval')
        stop.wait(interval)

def loop(database,season,interval,stop,provider=None,*,include_schedule=False):
    if interval<300: raise ValueError('Minimum polling interval is 300 seconds')
    while not stop.is_set():
        try:
            result=refresh(database,season,provider)
            logging.info('Stats refresh: %s',json.dumps(result))
            if result.get('archived'): return
        except Exception:
            logging.exception('Stats refresh failed; retry on next interval')
        if include_schedule and not stop.is_set():
            try: logging.info('Schedule refresh: %s',json.dumps(refresh_schedule(database,season)))
            except Exception: logging.exception('Schedule refresh failed; retry on next interval')
        stop.wait(interval)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('database'); p.add_argument('season'); p.add_argument('--interval',type=int,default=0); a=p.parse_args()
    if a.interval: loop(a.database,a.season,a.interval,threading.Event())
    else: print(json.dumps(refresh(a.database,a.season)))
