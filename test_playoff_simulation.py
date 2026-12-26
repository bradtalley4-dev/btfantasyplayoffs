"""Offline Super Bowl rehearsal using the scheduler, review queue and publication API."""
import csv
from contextlib import closing
from decimal import Decimal
from types import SimpleNamespace

import pytest

import bdl_adapter
import live_scheduler
from lifecycle import LifecycleStore
from official_publication import inspect, publish
from postgame_reconciliation import fetch_and_reconcile
from provisional_dashboard import dashboard
from reconciliation_store import ReviewStore
from scoreboard import games, save
from scoring import BASE
from staging import populate
from stat_controls import review_queue
from updates import FileProvider

YEAR = '2099'
GAME = '2099_22_ATL_PIT'
POWER = 'PIT-DL-1'
STANDARD = 'PIT-DL-2'


class FictionalFeed:
    status = 'In Progress'
    solo = 4
    sacks = 0

    def find_game_row(self, game):
        assert game == GAME
        return dict(status=self.status, home_score=24, visitor_score=21)

    def find_game(self, game):
        assert game == GAME
        return '77'

    def game_stats(self, external):
        assert external == '77'
        rows = []
        for pid in (1, 2):
            row = dict(player=dict(id=pid, position='DL'), team=dict(abbreviation='PIT'),
                       game=dict(id=77), solo_tackles=0, total_tackles=0, defensive_sacks=0,
                       tackles_for_loss=0, passes_defended=0, fumbles_recovered=1)
            if pid == 1:
                row.update(solo_tackles=self.solo, total_tackles=self.solo,
                           defensive_sacks=self.sacks, fumbles_touchdowns=1,
                           interception_touchdowns=1)
            rows.append(bdl_adapter.normalize(row))
        return rows


def test_super_bowl_rehearsal(tmp_path, monkeypatch):
    path = tmp_path/'rehearsal.db'
    populate(path)
    feed = FictionalFeed()
    monkeypatch.setattr(bdl_adapter, 'Client', lambda: feed)
    # Advance only the scheduler's year check for the fictional season.
    monkeypatch.setattr(live_scheduler, 'time', SimpleNamespace(
        gmtime=lambda: SimpleNamespace(tm_year=2099)))
    monkeypatch.setenv('BT_AUTO_LIVE_GAME_STATUS', '1')
    monkeypatch.setenv('BT_AUTO_POSTGAME_RECONCILE', '1')
    reference = tmp_path/'postgame.csv'

    def tick():
        report = live_scheduler.run(path, YEAR, supplement=lambda db,y:
                                    fetch_and_reconcile(db, y, FileProvider(reference)))
        assert not report['failed'] and report['eligible'] == 1
        assert not report['postgame'].get('error')
        return report['postgame']

    store = LifecycleStore(path)
    with closing(store.db), closing(ReviewStore(path)) as review:
        store.close(YEAR)
        store.reveal(YEAR)
        save(store, YEAR, dict(game=GAME, round='SB', home='PIT', away='ATL', status='scheduled'))
        for pid, player in enumerate((POWER, STANDARD), 1):
            review.approve_mapping('bdl', str(pid), player, confirmed=True)

        def totals(rows):
            return {int(r['name'][-2:]): Decimal(str(r['total'])) for r in rows}

        def preview():
            return totals(dashboard(store, path, YEAR)['entries'])

        def decide(category, value):
            item, = [i for i in review_queue(store,YEAR)['items']
                     if i['player']==POWER and i['category']==category]
            return review_queue(store, YEAR, dict(action='confirm', item=item,
                                                   confirmed=True, value=value))

        initial = store.standings(YEAR)
        assert len(initial)==12 and not any(totals(initial).values())
        assert not any(preview().values())
        assert games(store,YEAR)[0]['status']=='scheduled'
        assert not tick()['attempted']
        assert games(store,YEAR)[0]['status']=='live'
        # Four solos and one recovery. Neither TD signal may contribute yet.
        assert preview()[11] == Decimal('10.00')
        feed.sacks = 1
        assert not tick()['attempted']
        assert preview()[11] == Decimal('22.50')
        assert store.standings(YEAR)==initial

        # Supply explicit reference zeroes for every other player on both teams.
        with reference.open('w', newline='') as stream:
            writer = csv.DictWriter(stream,fieldnames=['season','season_type','game_id',
                                                       'player_id','team','def_fumbles_forced',*BASE])
            writer.writeheader()
            for player,team in store.db.execute(
                    "SELECT id,team FROM player WHERE season=? AND team IN ('PIT','ATL')",(YEAR,)):
                stats = dict.fromkeys([*BASE,'def_fumbles_forced'],0)
                if player==POWER:
                    stats.update(def_tackles_solo=3, def_sacks=1, def_qb_hits=2,
                                 fumble_recovery_opp=1, def_tds=1)
                if player==STANDARD:
                    stats.update(fumble_recovery_opp=1)
                writer.writerow(dict(season=YEAR,season_type='POST',game_id=GAME,
                                     player_id=player,team=team,**stats))
        feed.status = 'Final/OT'
        assert tick()['result']['matched']==28
        match, = games(store,YEAR)
        assert match['status']=='reported'
        assert tick()['result']['changed']==0
        queue=review_queue(store,YEAR)
        warning, = queue['warnings']
        assert warning['category']=='def_qb_hits'
        assert queue['count']==3  # grouped outage, disputed tackle, one TD
        td, = [r for r in queue['items'] if r['category']=='def_tds']
        assert td['signals']==dict(fumbles_touchdowns='1',interception_touchdowns='1',postgame='1')
        decide('def_tackles_solo',4)
        decide('def_tds',1)
        assert decide('def_qb_hits',2)['count']==1
        feed.solo=5
        for _ in range(2):
            assert tick()['ok']
            assert preview()[11]==Decimal('40.00')
            assert store.standings(YEAR)==initial
        save(store,YEAR,dict(match,status='final'))
        options=dict(confirmed=True,coverage_reviewed=True,reason='Fictional box score verified')
        blocked=inspect(store,YEAR,GAME)
        assert not blocked['ready']
        with pytest.raises(ValueError,match='Incomplete'):
            publish(store,YEAR,GAME,blocked['token'],**options)
        assert review_queue(store,YEAR,dict(action='coverage',alert=warning,confirmed=True,
                            reason='Verified two QB hits in fixture'))['count']==0
        with pytest.raises(ValueError,match='Stale'):
            publish(store,YEAR,GAME,blocked['token'],**options)
        plan=inspect(store,YEAR,GAME)
        assert plan['ready'] and not plan['absent'] and plan['records']==28
        assert store.standings(YEAR)==initial
        assert publish(store,YEAR,GAME,plan['token'],**options)['changed']==28
        final=store.standings(YEAR)
        # 32 base = 4 solo points + 10 sack + 8 hits + 4 recovery + 6 TD.
        # Participant 08 also owns the standard player and predicted PIT.
        expected={n:Decimal(0) for n in range(1,13)}
        expected.update({3:4,7:4,8:Decimal('55.00'),11:Decimal('40.00')})
        assert totals(final)==preview()==expected
        assert final[0]['bonus']==11.00 and final[1]['bonus']==0
        assert publish(store,YEAR,GAME,inspect(store,YEAR,GAME)['token'],**options)['changed']==0
        decide('def_tackles_solo',8)
        expected.update({8:Decimal('61.25'),11:45})
        assert tick()['ok']
        assert totals(store.standings(YEAR))==preview()==expected
        assert publish(store,YEAR,GAME,inspect(store,YEAR,GAME)['token'],**options)['changed']==0
        assert totals(store.standings(YEAR))==expected
        assert store.db.execute('SELECT count(*) FROM stat').fetchone()==(28,)
        assert store.db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        assert not store.db.execute('PRAGMA foreign_key_check').fetchall()

    with closing(LifecycleStore(path).db) as db:
        assert db.execute('SELECT count(*) FROM game').fetchone()==(1,)
        assert db.execute('SELECT count(*) FROM stat_override WHERE applied=1').fetchone()==(3,)
