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
