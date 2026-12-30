"""Opt-in single-host live refresh coordinator; no official publication."""
import fcntl, logging, re, time, os, threading
from datetime import datetime, timezone
import json, sqlite3
from pathlib import Path
from contextlib import closing

def _read(database, season):
    path=Path(database).resolve()
    if not path.exists(): return {}
    with closing(sqlite3.connect(path,timeout=10)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_refresh_report'").fetchone(): return {}
        row=db.execute('SELECT report FROM live_refresh_report WHERE season=?',(season,)).fetchone()
        return json.loads(row[0]) if row else {}

def _write(database, season, report):
    with closing(sqlite3.connect(Path(database).resolve(),timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS live_refresh_report (season TEXT PRIMARY KEY, report TEXT NOT NULL)')
        db.execute('INSERT OR REPLACE INTO live_refresh_report VALUES (?,?)',(season,json.dumps(report)))

def status(database, season):
    return dict(postgame_enabled=os.getenv("BT_AUTO_POSTGAME_RECONCILE")=="1", enabled=os.environ.get("BT_AUTO_LIVE_SEASON")==season, interval_seconds=int(os.environ.get("BT_AUTO_LIVE_INTERVAL","900")), report=_read(database,season), official=False)

from batch_reconciliation import refresh_batch
from postgame_reconciliation import fetch_and_reconcile

def postgame_due(database, season):
    from lifecycle import LifecycleStore
    from scoreboard import games
    with closing(LifecycleStore(database).db) as db:
        store=LifecycleStore.__new__(LifecycleStore); store.db=db
        return store.state(season)[1] and not store.archived(season) and any(g["status"] in ("reported","final") for g in games(store,season))

def postgame_cycle(database, season, enabled, supplement, due=postgame_due):
    postgame={'enabled':enabled,'attempted':False}
    if postgame['enabled']:
        try:
            if due(database,season):
                postgame['attempted']=True
                postgame['result']=supplement(database,season)
                postgame['ok']=True
        except Exception as exc:
            postgame['ok']=False
            postgame['error']=type(exc).__name__
    return postgame

def run(database, season, *, batch=refresh_batch, supplement=fetch_and_reconcile, due=postgame_due):
    if not isinstance(season,str) or not re.fullmatch(r'20[0-9]{2}',season) or int(season)>time.gmtime().tm_year:
        raise ValueError('Select a real NFL season')
    with open(str(Path(database).resolve())+'.update.lock','a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return {'busy':True,'official':False}
        stamp=lambda: datetime.now(timezone.utc).isoformat()
        try:
            status_results=[]
            if os.environ.get("BT_AUTO_LIVE_GAME_STATUS")=="1":
                from live_game_status import refresh_status
                from bdl_adapter import Client
                client=Client()
                status_results=refresh_status(database,season,client)
                result=batch(database,season,limit=13,client=client)
            else:
                result=batch(database,season,limit=13)
            postgame=postgame_cycle(database, season, os.getenv('BT_AUTO_POSTGAME_RECONCILE')=='1', supplement, due)
            result['postgame']=postgame
            result["status_results"]=status_results
            summary=dict(at=stamp(),eligible=result.get('eligible'),failed=result.get('failed'),games=[dict(game=r['game'],ok=r['ok'],error=r.get('error'),matched=r.get('result',{}).get('matched'),unresolved=len(r.get('result',{}).get('unresolved',[]))) for r in result.get('results',[])])
            prior=_read(database,season)
            summary['status_results']=status_results
            summary['postgame']=postgame
            summary['last_success']=summary['at'] if summary['eligible'] and summary['failed']==0 and not postgame.get('error') and not any(x.get('error') for x in status_results) else prior.get('last_success')
            _write(database,season,summary)
            return result
        except Exception as exc:
            _write(database,season,dict(at=stamp(),error=type(exc).__name__,last_success=_read(database,season).get('last_success')))
            raise

def loop(database,season,interval,stop,*,refresh=run):
    if interval<300: raise ValueError('Minimum interval is 300 seconds')
    while not stop.is_set():
        try:
            result=refresh(database,season)
            logging.info('Live refresh: eligible=%s failed=%s busy=%s',result.get('eligible'),result.get('failed'),result.get('busy',False))
        except Exception as exc:
            logging.warning('Live refresh failed: %s; retry next interval',type(exc).__name__)
        stop.wait(interval)
