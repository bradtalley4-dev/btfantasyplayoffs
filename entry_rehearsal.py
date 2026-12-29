"""Short-lived staging invitations. A separate temporary database per rehearsal."""
import tempfile
import threading
import time
from pathlib import Path
from contextlib import closing

from backend import digest
from lifecycle import LifecycleStore
from pool_draft import validate_feasibility

_sessions = {}
_lock = threading.Lock()
TTL = 7200
READ = {'/api/me','/api/draft','/api/seasons','/api/pool/2026','/api/rules/2026',
        '/api/research/2026','/api/dashboard/2026','/api/update-status/2026'}
WRITE = {'/api/insurance','/api/draft','/api/submit','/api/league/chat'}


def expire(keys):
    with _lock:
        for key in keys:
            _sessions.pop(key,None)


def start():
    from league import historical_pool
    with _lock:
        if len(_sessions)>=10:
            raise ValueError('Five rehearsals are already open. Use an existing link or wait for expiry.')
    draft=historical_pool()
    validate_feasibility(draft)
    if not any(p.get('weekly') for p in draft['players']):
        raise ValueError('No regular-season scores available for rehearsal')
    folder=tempfile.TemporaryDirectory(prefix='bt-entry-')
    deadline=time.time()+TTL
    store=open_store(folder)
    with closing(store.db):
        store.new_season('2026',deadline,draft['teams'],draft['players'])
        invitations=[dict(name=name,token=store.invite('2026',name))
                     for name in ('Practice Alex','Practice Jordan')]
    return register(folder,invitations,deadline,len(draft['players']))


def register(folder,invitations,deadline,players):
    keys=[digest(i['token']) for i in invitations]
    with _lock:
        if len(_sessions)+len(keys)>10:
            raise ValueError('Five rehearsals are already open. Use an existing link or wait for expiry.')
        for key in keys:
            _sessions[key]=(deadline,folder)
    timer=threading.Timer(TTL,expire,args=(keys,))
    timer.daemon=True
    timer.start()
    return dict(invitations=invitations,deadline=deadline,players=players)


def open_store(folder):
    store=LifecycleStore(Path(folder.name)/'practice.db')
    store.rehearsal_folder=folder  # Keep the directory alive through in-flight requests.
    return store


def connect(path,post,token):
    if path not in (WRITE if post else READ):
        raise PermissionError('Unavailable in entry rehearsal')
    with _lock:
        item=_sessions.get(digest(token))
    if not item or time.time()>=item[0]:
        raise PermissionError('Rehearsal link expired or invalid. Start a new rehearsal in staging.')
    return open_store(item[1])
