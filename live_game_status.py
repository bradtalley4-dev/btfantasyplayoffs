"""Conservative opt-in scoreboard refresh for known scheduled games."""
import re
from bdl_adapter import game_scores
from contextlib import closing
from lifecycle import LifecycleStore
from scoreboard import games, save


def snapshot(row, game):
    raw=str(row.get('status','')).strip().lower()
    status={'in progress':'live','live':'live','halftime':'halftime','final':'reported','final/ot':'reported'}.get(raw)
    if re.fullmatch(r'(?:(?:0?[0-9]|1[0-4]):[0-5][0-9]|15:00) - (?:1st|2nd|3rd|4th|ot)', raw):
        status='live'
    if not status or game['status']=='final': return None
    h,a=game_scores(row)
    if any(type(x) is not int or x<0 for x in (h,a)): return None
    if status=='reported' and h==a: return None
    if game['status']=='reported' and status!='reported': return None
    return dict(game, status=status,home_score=h,away_score=a)


def refresh_status(path,season,client):
    with closing(LifecycleStore(path).db) as db:
        store=LifecycleStore.__new__(LifecycleStore); store.db=db
        if not store.state(season)[1] or store.archived(season): raise ValueError('Season must be locked and unarchived')
        schedule=games(store,season)
        results=[]
        for game in schedule:
            if game['status'] in ('final','postponed'): continue
            try:
                update=snapshot(client.find_game_row(game['game']),game)
                if update and any(update[k]!=game[k] for k in ('status','home_score','away_score')):
                    save(store,season,update)
                    results.append(dict(game=game['game'],updated=True))
                else: results.append(dict(game=game['game'],updated=False))
            except Exception as exc:
                results.append(dict(game=game['game'],updated=False,error=type(exc).__name__))
        return results
