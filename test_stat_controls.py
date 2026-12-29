import csv
import json
import sqlite3
import threading
from contextlib import closing
from http.client import HTTPConnection

import pytest

from bdl_adapter import normalize
from ingest import ingest
from lifecycle import LifecycleStore
from live_game_status import snapshot
from live_reconciliation import refresh
from official_publication import inspect, publish
from postgame_reconciliation import reconcile
from provisional import player_preview
from reconciliation_store import ReviewStore
from scoreboard import save
from scoring import BASE
from staging import populate
from stat_controls import RECOVERY, review_queue, read_row

Y = '2099'
G = '2099_19_DEN_BUF'
P = 'BUF-LB-1'
KEY = (Y, G, P)
ZERO = dict.fromkeys([*BASE,'def_fumbles_forced'], 0)


@pytest.fixture
def competition(tmp_path):
    path = tmp_path/'fictional.db'
    populate(path)
    store = LifecycleStore(path)
    store.close(Y)
    store.reveal(Y)
    save(store, Y, dict(game=G, round='WC', home='BUF', away='DEN',
                        status='final', home_score=20, away_score=10))
    with closing(store.db), closing(ReviewStore(path)) as review:
        review.approve_mapping('bdl','1',P,confirmed=True)
        yield store, review, path


def row(**kwargs):
    return normalize(dict(player={'id':1}, game={'id':2}, team={'abbreviation':'BUF'}, **kwargs))


class Feed:
    def __init__(self, **fields):
        self.fields = fields

    def find_game(self, game):
        return '2'

    def game_stats(self, game):
        return [row(**self.fields)]


def decide(store, category, value=None, action='confirm', withdrawal=False):
    items = review_queue(store,Y)['items']
    item, = [i for i in items if i['category']==category]
    return review_queue(store,Y,dict(item=item,action=action,confirmed=True,value=value,confirm_withdrawal=withdrawal,checked_overlap=True))


def csv_import(store, path, **fields):
    data = dict(ZERO, season=Y,season_type='POST',week=19,game_id=G,
                player_id=P,team='BUF',opponent_team='DEN')
    data.update(fields)
    file = path.with_suffix('.csv')
    with file.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(data))
        writer.writeheader()
        writer.writerow(data)
    return ingest(store,Y,file,partial=True)


@pytest.mark.parametrize('own,opp',[(1,0),(0,1),(1,1)])
def test_recovery_and_repeated_import(competition,own,opp):
    store, review, path = competition
    fields = dict(fumble_recovery_own=own,fumble_recovery_opp=opp)
    csv_import(store,path,**fields)
    assert csv_import(store,path,**fields)['changes']['unchanged']==1
    assert store.dashboard(Y)['leaders'][0]['score']==4*(own+opp)
    assert row(fumbles_recovered=own+opp)['stats'][RECOVERY]==str(own+opp)
    assert store.db.execute('SELECT count(*) FROM stat').fetchone()==(1,)


def test_duplicate_td_and_review_publication(competition):
    store, review, path = competition
    feed = Feed(fumbles_touchdowns=1,interception_touchdowns=1,kick_return_touchdowns=1)
    refresh(path,Y,G,client=feed)
    assert refresh(path,Y,G,client=feed)['changed']==0
    reconcile(path,Y,{(G,P):dict(ZERO,team='BUF',def_tds=1)})
    queue = review_queue(store,Y)
    assert queue['count']==2
    assert not inspect(store,Y,G)['ready']
    assert float(player_preview(review.get(*KEY),'LB')['points'])==0
    item, = [i for i in queue['items'] if i['category']=='def_tds']
    assert item['signals']['interception_touchdowns']==item['signals']['fumbles_touchdowns']=='1'
    decide(store,'def_tds',1)
    with pytest.raises(ValueError,match='Stale'):
        review_queue(store,Y,dict(item=item,confirmed=True,action='confirm',value=1))
    assert decide(store,'special_teams_tds',action='dismiss')['count']==0
    refresh(path,Y,G,client=feed)
    assert review_queue(store,Y)['count']==0
    assert not read_row(store.db,KEY)
    for expected in (1,0):
        plan=inspect(store,Y,G)
        assert publish(store,Y,G,plan['token'],confirmed=True,coverage_reviewed=True,
                       reason='fictional test')['changed']==expected
    assert store.dashboard(Y)['leaders'][0]['score']==6
    with pytest.raises(ValueError,match='withdrawal'):
        decide(store,'def_tds',action='remove')
    assert decide(store,'def_tds',action='remove',withdrawal=True)['count']==1
    assert not inspect(store,Y,G)['ready']


def test_protected_overrides_and_restore(competition):
    store, review, path = competition
    csv_import(store,path,def_sacks=1)
    store.record(Y,G,'WC','BUF','DEN',P,dict(def_sacks=3,special_teams_tds=1))
    for n in (2,4,4):
        refresh(path,Y,G,client=Feed(defensive_sacks=n))
        reconcile(path,Y,{(G,P):dict(ZERO,team='BUF',def_sacks=n)})
        csv_import(store,path,def_sacks=n)
        assert float(read_row(store.db,KEY)['def_sacks'])==3
        assert review.get(*KEY)['values']['def_sacks']=='3'
        assert store.dashboard(Y)['leaders'][0]['score']==36
    current=next(i for i in review_queue(store,Y)['items'] if i['category']=='def_sacks')
    override=current['override']
    assert float(override['original'])==1 and override['source']=='commissioner' and override['at']>0
    decide(store,'def_sacks',action='remove')
    assert float(read_row(store.db,KEY)['def_sacks'])==4
    assert float(review.get(*KEY)['values']['def_sacks'])==4
    assert store.dashboard(Y)['leaders'][0]['score']==46


def test_unknown_zero_and_imported_td(competition):
    store, review, path = competition
    csv_import(store,path,def_sacks='',passing_yards='',def_tds=1)
    pending=review_queue(store,Y)
    assert {i['category'] for i in pending['items']}=={'def_sacks','def_tds'}
    assert 'def_sacks' not in read_row(store.db,KEY)
    assert 'def_tds' not in read_row(store.db,KEY)
    csv_import(store,path,def_sacks=0,def_tds=1)
    assert review_queue(store,Y)['count']==1
    assert read_row(store.db,KEY)['def_sacks']==0
    decide(store,'def_tds',1)
    csv_import(store,path,def_tds=1)
    assert store.dashboard(Y)['leaders'][0]['score']==6
    assert review_queue(store,Y)['count']==0


def test_power_and_prediction_recalculation(competition):
    s, _, path = competition
    entry=next(e for e in s.public(Y) if e['picks']['AFC-D'].split('-')[0]==e['pred']['AFC'])
    p=entry['picks']['AFC-D']
    def result():
        return next(e for e in s.dashboard(Y)['entries'] if e['name']==entry['name'])
    for n in (1,2,0):
        s.record(Y,'fictional-SB','SB',entry['pred']['AFC'],entry['pred']['NFC'],p,{RECOVERY:n})
        r=result()
        assert (r['rounds']['SB'],r['bonus'],r['total'])==(5*n,1.25*n,6.25*n)


def test_additive_migration_archive(competition):
    store, _, path = competition
    store.record(Y,G,'WC','BUF','DEN',P,{RECOVERY:1})
    db=store.db
    rules=store.rules(Y)
    rules['LB'][RECOVERY]=7
    db.execute('UPDATE scoring_config SET rules=? WHERE season=?',(json.dumps(rules),Y))
    db.execute("INSERT INTO archive VALUES (?,'native',?,1)",(Y,json.dumps(dict(rules=rules))))
    for name in ('stat_override','stat_provider'):
        db.execute('DROP TABLE '+name)
    before=store.standings(Y)
    for _ in range(2):
        reopened=LifecycleStore(path)
        with closing(reopened.db):
            assert reopened.rules(Y)==rules and reopened.standings(Y)==before
            assert reopened.dashboard(Y)['leaders'][0]['score']==7
            assert reopened.db.execute('PRAGMA integrity_check').fetchone()==('ok',)
            assert reopened.db.execute('PRAGMA foreign_key_check').fetchall()==[]
            with pytest.raises(ValueError,match='archived'):
                reopened.record(Y,G,'WC','BUF','DEN',P,{RECOVERY:2})
            assert review_queue(reopened,Y)['items']==[]


def test_ot_completion():
    assert snapshot(dict(status='Final/OT',home_score=23,visitor_score=20),
                    {'status':'live'})['status']=='reported'


def test_health_endpoint(competition,monkeypatch):
    monkeypatch.setenv('BT_DEMO','0')
    import server
    _, _, path=competition
    monkeypatch.setattr(server,'STAGING','s'*24)
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        try:
            missing=path.with_name('missing.db')
            for db,code,state in [(path,200,'ok'),(missing,503,'unavailable')]:
                monkeypatch.setattr(server,'DB',str(db))
                with closing(HTTPConnection('127.0.0.1',http.server_port,timeout=3)) as client:
                    client.request('GET','/healthz')
                    response=client.getresponse()
                    assert response.status==code and json.load(response)=={'status':state}
            assert not missing.exists()
        finally:
            http.shutdown()
            thread.join()


def test_approved_source_survives_new_revision_and_can_be_released(competition):
    store, review, path = competition
    first=review.stage(*KEY,dict(ZERO,def_sacks=2),dict(ZERO,def_sacks=1))
    review.decide(*KEY,first['revision'],'def_sacks','supplement','Checked box score')
    review.stage(*KEY,dict(ZERO,def_sacks=3),dict(ZERO,def_sacks=2))
    assert float(review.get(*KEY)['values']['def_sacks'])==1
    assert review_queue(store,Y)['count']==0
    assert decide(store,'def_sacks',action='remove')['count']==1
    assert review.get(*KEY)['disputes']['def_sacks']=={'live':'3','supplement':'2'}
    assert not read_row(store.db,KEY)


def test_missing_live_value_after_real_zero(competition):
    store, review, path=competition
    refresh(path,Y,G,client=Feed(defensive_sacks=0))
    assert not any(i['category']=='def_sacks' for i in review_queue(store,Y)['items'])
    refresh(path,Y,G,client=Feed(defensive_sacks=None))
    assert review.get(*KEY)['sources']['def_sacks']=='retained'
    assert any(i['category']=='def_sacks' for i in review_queue(store,Y)['items'])
    assert not inspect(store,Y,G)['ready']


def test_api_review_authentication_and_validation(competition,monkeypatch):
    monkeypatch.setenv('BT_DEMO','0')
    import server
    import secrets
    store, review, path=competition
    secret=secrets.token_hex(24)
    monkeypatch.setattr(server,'STAGING','')
    monkeypatch.setattr(server,'ADMIN',secret)
    monkeypatch.setattr(server,'DB',str(path))
    review.stage(*KEY,ZERO,dict(ZERO,special_teams_tds=1))
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        def request(token,**fields):
            with closing(HTTPConnection('127.0.0.1',http.server_port,timeout=3)) as client:
                client.request('POST','/api/admin/stat-review',json.dumps(dict(season=Y,**fields)),
                               {'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token})
                response=client.getresponse()
                return response.status,json.load(response)
        try:
            assert request('')[0]==403
            status,queue=request(secret)
            assert status==200 and queue['count']==1
            change=dict(item=queue['items'][0],action='confirm',confirmed=True)
            assert request(secret,value=-1,**change)[0]==400
            assert request(secret,value=1.5,**change)[0]==400
            assert request(secret,value=1,**change)[1]['count']==0
            assert not read_row(store.db,KEY)
        finally:
            http.shutdown()
            thread.join()


def legacy_schema(store):
    # Model the pre-controls schema. No provenance or migration marker existed.
    for table in ('stat_protection_migration', 'stat_override', 'stat_provider'):
        store.db.execute('DROP TABLE '+table)


def test_legacy_refresh_alert_release_and_restore(competition, tmp_path):
    from backup import copy_database
    store, _, path = competition
    legacy_schema(store)
    original = dict(def_sacks=2, def_tds=1, def_interceptions=0)
    store.db.execute('INSERT INTO stat VALUES (?,?,?,?)', (*KEY,json.dumps(original)))
    before = store.standings(Y)
    upgraded = LifecycleStore(path)
    with closing(upgraded.db):
        assert read_row(upgraded.db,KEY) == original
        for _ in range(2):
            csv_import(upgraded,path,def_interceptions=1)
            assert upgraded.standings(Y) == before
            queue = review_queue(upgraded,Y)
            assert queue['count'] == 3
            assert {i['category'] for i in queue['items'] if i['attention']} == set(original)
        item = next(i for i in queue['items'] if i['category']=='def_sacks')
        assert item['override']['source']=='legacy:unknown'
        assert float(item['removal']['standard'])==-20
        assert float(item['removal']['power'])==-25
        decide(upgraded,'def_sacks',action='remove')
        assert read_row(upgraded.db,KEY)['def_sacks']==0
    backup = tmp_path/'backup.db'
    restored = tmp_path/'restored.db'
    copy_database(path,backup)
    copy_database(backup,restored)
    reopened = LifecycleStore(restored)
    with closing(reopened.db):
        csv_import(reopened,restored,def_sacks=3,def_interceptions=1)
        values=read_row(reopened.db,KEY)
        assert values['def_sacks']==3 and float(values['def_tds'])==1
        assert float(values['def_interceptions'])==0
        assert review_queue(reopened,Y)['count']==2


@pytest.mark.parametrize('published',[None,1,2])
def test_migrate_current_approval_on_review_first_open(competition,published):
    store, review, path = competition
    review.stage(*KEY,dict(ZERO,def_sacks=1),dict(ZERO,def_sacks=2))
    legacy_schema(store)
    if published is not None:
        store.db.execute('INSERT INTO stat VALUES (?,?,?,?)',(*KEY,json.dumps({'def_sacks':published})))
    store.db.execute('INSERT INTO review_decision VALUES (?,?,?,?,?,?,?,?)',
                     (*KEY,1,'def_sacks','2','Verified box score',1234567))
    with closing(ReviewStore(path)) as migrated:
        for yards in (10,20,20):
            reconcile(path,Y,{(G,P):dict(ZERO,team='BUF',def_sacks=3,rushing_yards=yards)})
            assert migrated.get(*KEY)['values']['def_sacks']=='2'
            assert read_row(store.db,KEY).get('def_sacks')==published
        item=next(i for i in review_queue(store,Y)['items'] if i['category']=='def_sacks')
        pin=item['override']
        assert (pin['original'],pin['value'],pin['at'],pin['source'],pin['reason'])==(
            '1','2',1234567,'legacy:supplement','Verified box score')
        assert pin['applied'] is (published==2)
        assert store.db.execute('SELECT count(*) FROM review_decision').fetchone()==(1,)
        if published==1:
            decide(store,'def_sacks',action='remove')
            csv_import(store,path,def_sacks=0)
            assert float(read_row(store.db,KEY)['def_sacks'])==1
            assert {i['category'] for i in review_queue(store,Y)['items'] if i['attention']}=={'def_sacks','rushing_yards'}


def test_no_replacement_requires_explicit_fresh_consent(competition):
    store, _, path = competition
    csv_import(store,path,def_sacks=2)
    store.record(Y,G,'WC','BUF','DEN',P,{'def_sacks':3})
    csv_import(store,path,def_sacks=None)
    item,=review_queue(store,Y)['items']
    impact=item['removal']
    assert impact['withdrawal'] and impact['replacement'] is None
    assert float(impact['points'])==30 and float(impact['power'])==-37.5
    before=store.standings(Y)
    with pytest.raises(ValueError,match='withdrawal'):
        decide(store,'def_sacks',action='remove')
    assert store.standings(Y)==before and review_queue(store,Y)['items']==[item]
    csv_import(store,path,def_sacks=1)
    with pytest.raises(ValueError,match='Stale'):
        review_queue(store,Y,dict(item=item,action='remove',confirmed=True,confirm_withdrawal=True))
    assert store.standings(Y)==before
    csv_import(store,path,def_sacks=None)
    assert decide(store,'def_sacks',action='remove',withdrawal=True)['count']==1
    assert 'def_sacks' not in read_row(store.db,KEY)


def test_archive_skipped_and_migration_rollback(competition):
    store, review, path = competition
    review.stage(*KEY,dict(ZERO,def_sacks=1),dict(ZERO,def_sacks=2))
    legacy_schema(store)
    store.db.execute('INSERT INTO stat VALUES (?,?,?,?)',(*KEY,'{"def_sacks":1}'))
    store.db.execute('INSERT INTO review_decision VALUES (?,?,?,?,?,?,?,?)',
                     (*KEY,1,'def_sacks','9','Invalid decision',123))
    with pytest.raises(ValueError,match='Invalid legacy'):
        LifecycleStore(path)
    assert not store.db.execute("SELECT 1 FROM sqlite_master WHERE name='stat_protection_migration'").fetchone()
    store.db.execute("INSERT INTO archive VALUES (?,'native','{}',1)",(Y,))
    with closing(LifecycleStore(path).db) as db:
        assert not db.execute('SELECT 1 FROM stat_override').fetchone()
        assert read_row(db,KEY)=={'def_sacks':1}


def test_category_outage_and_missing_positive(competition):
    store,review,path=competition
    feed=Feed(defensive_sacks=0,tackles_for_loss=0,solo_tackles=1,total_tackles=1,passes_defended=0)
    for _ in range(2):
        refresh(path,Y,G,client=feed)
        reconcile(path,Y,{(G,P):dict(ZERO,team='BUF',def_tackles_solo=1,def_qb_hits=2)})
    queue=review_queue(store,Y)
    warning,=queue['warnings']
    assert warning['category']=='def_qb_hits' and queue['count']==1
    item,=queue['items']
    assert item['grouped'] and item['missing_positive'] and item['priority']=='High'
    assert not inspect(store,Y,G)['ready']
    request=dict(action='coverage',alert=warning,confirmed=True,reason='Checked gamebook')
    assert review_queue(store,Y,request)['count']==1
    refresh(path,Y,G,client=feed)
    assert not inspect(store,Y,G)['ready']
    with pytest.raises(ValueError):
        review_queue(store,Y,request)
    assert decide(store,'def_qb_hits',2)['count']==0
    assert inspect(store,Y,G)['ready']
    assert read_row(store.db,KEY)=={}


def test_identity_warning_and_refresh(competition):
    store,review,path=competition
    class Extra(Feed):
        def game_stats(self,game):
            return [dict(row(defensive_sacks=1),player_id='3',player_name='Missing Player'),
                    dict(row(defensive_sacks=0),player_id='4')]
    refresh(path,Y,G,client=Extra())
    alert,=review_queue(store,Y)['warnings']
    assert alert['name']=='Missing Player' and alert['priority']=='High'
    assert not read_row(store.db,KEY)
    refresh(path,Y,G,client=Feed())
    assert not review_queue(store,Y)['warnings']


def test_source_select_protects_disputed_publication(competition):
    store,review,path=competition
    csv_import(store,path,def_sacks=1)
    review.stage(*KEY,dict(ZERO,def_sacks=2),dict(ZERO,def_sacks=3))
    csv_import(store,path,def_sacks=3)
    assert float(read_row(store.db,KEY)['def_sacks'])==1
    item,=review_queue(store,Y)['items']
    assert float(item['impact']['base'])==-10 and float(item['impact']['power'])==-12.5
    result=decide(store,'def_sacks',999,action='supplement')
    assert result['items'][0]['override']['source']=='commissioner:supplement'
    assert float(read_row(store.db,KEY)['def_sacks'])==3
    assert result['count']==0


def test_cross_category_warning(competition):
    store,review,path=competition
    review.stage(*KEY,ZERO,ZERO,dict(fumbles_touchdowns=1,punt_return_touchdowns=1))
    items=review_queue(store,Y)['items']
    assert {r['related_touchdown'] for r in items}=={'def_tds','special_teams_tds'}
    assert all(r['priority']=='High' for r in items)
    with pytest.raises(ValueError,match='Verify both'):
        review_queue(store,Y,dict(action='confirm',item=items[0],value=1,confirmed=True))


def test_forced_fumbles_reconcile_and_protect(competition):
    store,review,path=competition
    csv_import(store,path,def_fumbles_forced='')
    assert [i['category'] for i in review_queue(store,Y)['items']]==['def_fumbles_forced']
    for _ in range(2):
        csv_import(store,path,def_fumbles_forced=1)
        assert store.dashboard(Y)['leaders'][0]['score']==8
    store.record(Y,G,'WC','BUF','DEN',P,{'def_fumbles_forced':2})
    csv_import(store,path,def_fumbles_forced=0)
    assert store.dashboard(Y)['leaders'][0]['score']==16
    decide(store,'def_fumbles_forced',action='remove')
    assert store.dashboard(Y)['leaders'][0]['score']==0
    refresh(path,Y,G,client=Feed(forced_fumbles=1))
    reconcile(path,Y,{(G,P):dict(ZERO,team='BUF',def_fumbles_forced=2)})
    for _ in range(2):
        snap=review.get(*KEY,raw=True)
        assert snap['values']['def_fumbles_forced']=='2'
        assert snap['sources']['def_fumbles_forced']=='supplement'
        assert 'def_fumbles_forced' not in snap['disputes']
        refresh(path,Y,G,client=Feed(forced_fumbles=3))
    assert review.get(*KEY)['values']['def_fumbles_forced']=='2'
    assert store.dashboard(Y)['leaders'][0]['score']==0


def test_two_forced_fumbles_super_bowl(competition):
    # Model Von Miller's two Super Bowl 50 forced fumbles in isolation.
    store, _, _ = competition
    entry = next(e for e in store.public(Y)
                 if e['picks']['AFC-D'].split('-')[0] == e['pred']['AFC'])
    player = entry['picks']['AFC-D']
    for count in (2, 2, 1):
        store.record(Y, 'fictional-SB', 'SB', entry['pred']['AFC'],
                     entry['pred']['NFC'], player, {'def_fumbles_forced': count})
        dashboard = store.dashboard(Y)
        assert dashboard['leaders'][0]['score'] == 8 * count
        result = next(e for e in dashboard['entries'] if e['name'] == entry['name'])
        assert result['rounds']['SB'] == 10 * count
        assert result['bonus'] == 2.5 * count
        assert result['total'] == 12.5 * count
