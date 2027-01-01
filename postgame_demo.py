"""Replay one fictional game with the real review and publication paths."""
import csv
import tempfile
from contextlib import closing
from pathlib import Path

from insurance_demo import YEAR, fixture, closing_store
from lifecycle import LifecycleStore
from live_reconciliation import refresh
from live_scheduler import postgame_cycle
from official_publication import inspect, publish
from postgame_reconciliation import fetch_and_reconcile
from reconciliation_store import ReviewStore
from scoreboard import save
from scoring import BASE, FORCED
from stat_controls import review_queue
from updates import FileProvider

GAME = YEAR+'_19_BAL_BUF'
PLAYER = 'BUFLB'
TACKLES = 'def_tackles_solo'


class PracticeFeed:
    def find_game(self, game):
        return '1'

    def game_stats(self, game):
        return [dict(game_id=game, player_id='1', team='BUF',
                     stats=dict(dict.fromkeys(BASE, 0), def_tackles_solo=4))]


def request(data):
    choice = data.get('choice')
    if data.get('action') == 'publish':
        if not choice or data.get('confirmed') is not True or data.get('coverage') is not True:
            raise ValueError('Resolve the practice discrepancy and confirm coverage')
        reason = data.get('reason')
        if not isinstance(reason, str) or not 0 < len(reason.strip()) <= 1000:
            raise ValueError('Enter a practice review reason')
        return run(choice, reason=reason)
    if data.get('action') not in (None, 'preview'):
        raise ValueError('Unknown rehearsal action')
    return run(choice, preview=True)


def run(choice=None, *, preview=False, reason=None):
    if choice not in (None,'live','supplement'):
        raise ValueError('Choose one of the practice sources')
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'practice.db'
        with closing_store(LifecycleStore(path)) as store:
            return replay(store, path, choice, preview=preview, reason=reason)


def replay(store, path, choice, *, preview=False, reason=None):
    fixture(store, alternate_defense=True)
    save(store,YEAR,dict(game=GAME, round='WC', away='BAL', home='BUF',
                         status='final', away_score=17, home_score=21))
    with closing(ReviewStore(path)) as review:
        review.approve_mapping('bdl','1',PLAYER,confirmed=True)
    refresh(path,YEAR,GAME,client=PracticeFeed())
    file = path.with_suffix('.csv')
    row = dict(dict.fromkeys(BASE,0), season=YEAR, season_type='POST', game_id=GAME,
               player_id=PLAYER, team='BUF', def_tackles_solo=3, def_fumbles_forced=1)
    with file.open('w',newline='') as stream:
        writer=csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)

    def cycle():
        result=postgame_cycle(path,YEAR,True,lambda db,y: fetch_and_reconcile(db,y,FileProvider(file)))
        if not result.get('ok') or result['result']['matched']!=1:
            raise ValueError('Practice reconciliation failed')
        return result['result']['changed']

    changed=cycle()
    repeated=cycle()
    queue=review_queue(store,YEAR)
    item=next(i for i in queue['items'] if i['category']==TACKLES)
    with closing(ReviewStore(path)) as review:
        snapshot=review.get(YEAR,GAME,PLAYER)
    initial=inspect(store,YEAR,GAME)
    report=dict(plan=initial,dispute=item['dispute'], forced=snapshot['values'][FORCED], changed=changed,
                repeated=repeated, blocked=not initial['ready'], official=False)
    if choice is None:
        return report
    review_queue(store,YEAR,dict(item=item,action=choice,confirmed=True))
    report['plan']=inspect(store,YEAR,GAME)
    report['before']=store.standings(YEAR)
    if preview:
        return report
    def commit():
        plan=inspect(store,YEAR,GAME)
        return publish(store,YEAR,GAME,plan['token'],confirmed=True,coverage_reviewed=True,
                       reason=reason or 'Isolated rehearsal with one fictional stat line')['changed']
    report['published']=commit()
    report['after']=store.standings(YEAR)
    report['repeat_publication']=commit()
    return report
