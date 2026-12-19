"""Staging-only invitation for the existing fictional season; never reset data."""
import secrets,time

def create_invitation(store, staging):
    if not staging:
        raise PermissionError('Available only in private staging')
    year='2099'
    deadline,locked,revealed=store.state(year)
    pool=store.pool(year)
    if not pool or any(not p['name'].startswith('Fictional ') for p in pool):
        raise ValueError('Fictional staging pool required')
    if locked or revealed or store.archived(year) or deadline<=time.time():
        raise ValueError('Fictional season is closed; no changes made')
    name='Browser Test '+secrets.token_hex(6)
    return dict(season=year,name=name,token=store.invite(year,name))

def create_completed(store, staging):
    from backend import OFF, DEF, conf
    if not staging: raise PermissionError('Available only in private staging')
    pool=store.pool('2099')
    teams=sorted({p['team'] for p in pool})
    if len(teams)!=14 or any(not p['name'].startswith('Fictional ') for p in pool): raise ValueError('Fictional staging pool required')
    picks={}
    def choose(slot, candidates):
        options=sorted(p['id'] for p in candidates if p['id'] not in picks.values())
        if not options: raise ValueError('Fictional pool cannot fill '+slot)
        picks[slot]=options[0]
    positions=[p for p,n in OFF.items() for _ in range(n)]
    for t,pos in zip(teams,positions):
        choose(t+'-O',[p for p in pool if p['team']==t and p['pos']==pos])
        choose(t+'-D',[p for p in pool if p['team']==t and p['pos'] in DEF])
    for c in ('AFC','NFC'):
        for side,group in [('O',OFF),('D',DEF)]:
            choose(c+'-'+side,[p for p in pool if conf(p['team'])==c and p['pos'] in group])
    pred={c:next(t for t in teams if conf(t)==c) for c in ('AFC','NFC')}
    result=create_invitation(store,staging)
    try: store.submit(result['token'],picks,pred)
    except Exception:
        from backend import digest
        store.db.execute('DELETE FROM invite WHERE token_hash=?',(digest(result['token']),))
        raise
    return dict(result,completed=True)
