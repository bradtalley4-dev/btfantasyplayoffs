"""Bounded sequential refresh of eligible games; never publishes scores."""
from contextlib import closing
from lifecycle import LifecycleStore
from scoreboard import games
from live_reconciliation import refresh
from bdl_adapter import Client

def refresh_batch(path, season, *, client=None, limit=13, refresh_one=refresh):
    if type(limit) is not int or not 1 <= limit <= 13:
        raise ValueError('Invalid game limit')
    season=str(season)
    with closing(LifecycleStore(path).db) as db:
        s=LifecycleStore.__new__(LifecycleStore); s.db=db
        if not s.state(season)[1] or s.archived(season):
            raise ValueError('Season must be locked and unarchived')
        schedule=games(s,season)
    eligible=[g['game'] for g in schedule if g['status'] in ('live','halftime','reported','final')]
    client=client or (Client() if eligible else None)
    results=[]
    for game in eligible[:limit]:
        try:
            results.append(dict(game=game,ok=True,result=refresh_one(path,season,game,client=client)))
        except Exception as exc:
            # Avoid exposing credentials or raw upstream responses in reports.
            results.append(dict(game=game,ok=False,error=type(exc).__name__))
    return dict(official=False,coverage_verified=False,results=results,eligible=len(eligible),deferred=eligible[limit:],skipped=[g['game'] for g in schedule if g['game'] not in eligible],failed=sum(not r['ok'] for r in results))
