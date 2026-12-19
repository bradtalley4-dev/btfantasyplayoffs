"""Provider-independent snapshot polling; historical CSV is the only verified adapter."""
import argparse, json, time, tempfile, shutil, urllib.request
from pathlib import Path
from ingest import ingest
from lifecycle import LifecycleStore

class FileProvider:
    def __init__(self,path): self.path=Path(path)
    def fetch(self,destination): shutil.copyfile(self.path,destination)

class HTTPSProvider:
    def __init__(self,url):
        if not url.startswith('https://'): raise ValueError('HTTPS required')
        self.url=url
    def fetch(self,destination):
        with urllib.request.urlopen(self.url,timeout=30) as response, open(destination,'wb') as out:
            if not response.geturl().startswith('https://'): raise ValueError('Insecure redirect')
            data=response.read(50_000_001)
            if len(data)>50_000_000: raise ValueError('Snapshot too large')
            out.write(data)

def poll(store,season,provider, *, partial=False):
    store.db.execute('CREATE TABLE IF NOT EXISTS update_status(season TEXT PRIMARY KEY,attempt REAL,success REAL,report TEXT,error TEXT)')
    if store.archived(season): return {'archived':True}
    attempt=time.time()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'snapshot.csv'; provider.fetch(path); report=ingest(store,season,path,partial=partial)
        store.db.execute('INSERT OR REPLACE INTO update_status VALUES (?,?,?,?,?)',(season,attempt,time.time(),json.dumps(report),None))
        return report
    except Exception as exc:
        store.db.execute('INSERT INTO update_status VALUES (?,?,NULL,NULL,?) ON CONFLICT(season) DO UPDATE SET attempt=excluded.attempt,error=excluded.error',(season,attempt,type(exc).__name__))
        raise

def status(store,season):
    if not store.db.execute("SELECT 1 FROM sqlite_master WHERE name='update_status'").fetchone(): return {'success':None,'provisional':True}
    row=store.db.execute('SELECT attempt,success,report,error FROM update_status WHERE season=?',(season,)).fetchone()
    return dict(attempt=row[0],success=row[1],report=json.loads(row[2]) if row[2] else None,error=row[3],provisional=True) if row else {'success':None,'provisional':True}

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('database'); p.add_argument('season'); p.add_argument('source'); p.add_argument('--interval',type=int,default=0); p.add_argument('--partial',action='store_true'); a=p.parse_args()
    if a.interval and a.interval<60: p.error('Minimum interval 60 seconds')
    provider=HTTPSProvider(a.source) if a.source.startswith('https://') else FileProvider(a.source)
    while True:
        s=LifecycleStore(a.database)
        try:
            result=poll(s,a.season,provider,partial=a.partial); print(json.dumps(result),flush=True)
            if result.get('archived'): break
        except Exception as exc:
            print(type(exc).__name__,flush=True)
            if not a.interval: raise
        finally: s.db.close()
        if not a.interval: break
        time.sleep(a.interval)
