import json
import threading
from contextlib import closing
from http.client import HTTPConnection
from types import SimpleNamespace

import pytest
import rehearsal
from bdl_adapter import normalize


class Feed:
    status = 'Scheduled'
    attempts = 0
    yards = 0
    fail = False

    def page(self, params, endpoint):
        assert endpoint == 'games'
        game = dict(id=42, year=2025, season=2025, week=17, postseason=False,
                    home_team=dict(abbreviation='BUF'), visitor_team=dict(abbreviation='DEN'),
                    home_score=24, visitor_score=21, status=self.status)
        return dict(data=[game], meta={})

    def game_stats(self, game):
        assert game == '42'
        self.attempts += 1
        if self.fail:
            raise RuntimeError('sensitive test string')
        if self.status == 'Scheduled':
            return []
        return [normalize(dict(player=dict(id=7,first_name='Test'), team=dict(abbreviation='DEN'),
                              game=dict(id=42), passing_yards=self.yards, solo_tackles=1,
                              defensive_sacks=0, fumbles_touchdowns=1, interception_touchdowns=1))]


@pytest.fixture
def setup(tmp_path,monkeypatch):
    db = tmp_path/'isolated.db'
    clock = SimpleNamespace(now=1_800_000_000)
    feed = Feed()
    monkeypatch.setattr(rehearsal,'time',SimpleNamespace(time=lambda:clock.now))
    monkeypatch.setattr(rehearsal,'Client',lambda:feed)
    return db,clock,feed


def test_restores_and_collects_once(setup):
    db,clock,feed = setup
    rec = rehearsal.Recorder(db)
    rec.tick()
    assert not rec.path.exists() and not feed.attempts
    rec.start(2025,17,'42')
    with pytest.raises(ValueError,match='already'):
        rec.start(2025,17,'42')
    rec.tick()
    clock.now+=299
    rehearsal.Recorder(db).tick()
    assert feed.attempts==1
    clock.now+=1
    feed.status='Live'
    rec=rehearsal.Recorder(db)
    rec.tick()
    assert rec.status()[0]['last_data']==clock.now
    clock.now+=300
    feed.status='Final/OT'
    rec.tick()
    deadline=clock.now+12*3600
    assert rec.status()[0]['deadline']==deadline
    clock.now=deadline-300
    rec.tick()
    assert feed.attempts==4
    clock.now=deadline
    rec.tick()
    assert feed.attempts==4 and rec.status()[0]['state']=='complete'
    assert not db.exists()


def test_stop_retention_and_limit(setup):
    db,clock,feed=setup
    rec=rehearsal.Recorder(db)
    with pytest.raises(ValueError):
        rec.start(2025,17,'43')
    for sid in range(1,6):
        rec.start(2025,17,'42')
        rec.stop(sid)
        rec.tick()
    rec.start(2025,17,'42')
    clock.now+=48*3600
    rec.tick()
    assert not feed.attempts
    assert [r['id'] for r in rec.status()]==[6,5,4,3,2]
    assert rec.status()[0]['state']=='complete'


def test_rehearsal_http(setup,monkeypatch):
    db,clock,feed=setup
    monkeypatch.setenv('BT_DEMO','0')
    monkeypatch.setenv('BT_MODE','staging')
    import server
    monkeypatch.setattr(server,'DB',str(db))
    monkeypatch.setattr(server,'LIMITER',server.RateLimiter())
    monkeypatch.setattr(server,'ADMIN','test-only')
    monkeypatch.setattr(server,'STAGING','')
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        def request(action,status=200,secret='test-only',**kw):
            with closing(HTTPConnection('127.0.0.1',http.server_port,timeout=5)) as conn:
                conn.request('POST','/api/admin/rehearsal',json.dumps(dict(action=action,**kw)),
                             {'Content-Type':'application/json','X-BT-Authorization':'Bearer '+secret})
                res=conn.getresponse()
                assert res.status==status
                return json.load(res)
        try:
            for action in ('games','start','status','stop','download','forced'):
                request(action,403,'')
            game=dict(year=2025,week=17,game='42')
            request('start',400,**game)
            request('start',confirmed=True,**game)
            request('forced',400,id=1)
            rec=rehearsal.Recorder(db)
            feed.status='Live'
            for fail,yards in [(False,0),(True,50),(False,40),(False,None)]:
                feed.fail,feed.yards=fail,yards
                rec.tick()
                clock.now+=300
            assert request('status')['sessions'][0]['errors']==1
            request('stop',id=1,confirmed=True)
            report=request('download',id=1)
            assert 'sensitive' not in json.dumps(report) and not report['official']
            a,b,c,d=report['samples']
            assert a['snapshot']['touchdowns'][0]['possible_overlap']
            assert 'def_qb_hits' in a['snapshot']['missing_categories']
            assert b['error'] and c['snapshot']['changes']==[['7','passing_yards','0','40']]
            assert d['snapshot']['changes']==[['7','passing_yards','40',None]]
            assert not db.exists()
            monkeypatch.setenv('BT_MODE','production')
            request('status',403)
        finally:
            http.shutdown()


def test_overnight_report(setup):
    import io
    db,clock,feed=setup
    rec=rehearsal.Recorder(db)
    rec.start(2025,17,'42')
    feed.status='Live'
    one=feed.game_stats

    def full_game(game):
        player=one(game)[0]
        return [dict(player,player_id=str(i)) for i in range(80)]
    feed.game_stats=full_game
    # Four hours of activity, then twelve hours of reconciliation.
    for i in range(193):
        if i<48:
            feed.yards=i
        elif i==48:
            feed.status='Final'
        elif i==191:
            feed.yards=46
        rec.tick()
        clock.now+=300
    assert rec.status()[0]['state']=='complete'
    handler=SimpleNamespace(wfile=io.BytesIO(),send_response=lambda code:None,
                            send_header=lambda k,v:None,end_headers=lambda:None)
    rec.download(1,handler)
    raw=handler.wfile.getvalue()
    assert len(raw)<32*1024*1024
    samples=json.loads(raw)['samples']
    assert len(samples)==192
    assert len(samples[0]['snapshot']['player_updates'])==80
    assert samples[50]['snapshot']['player_updates']=={}
    assert samples[-1]['snapshot']['changes'][0]==['0','passing_yards','47','46']
    assert samples[-1]['snapshot']['player_updates']['0']['values']['passing_yards']=='46'


def test_forced_audit(setup,tmp_path):
    from forced_audit import check_game
    from updates import FileProvider
    from scoring import FORCED
    db,clock,feed=setup
    feed.status='Final'
    session=dict(year=2025,week=17,matchup=dict(away='DEN',home='BUF',id='42'))
    source=tmp_path/'weekly.csv'
    source.write_text('season,season_type,week,game_id,team,player_display_name,def_fumbles_forced\n'
                      '2025,REG,17,2025_17_DEN_BUF,DEN,Test,1\n'
                      '2025,REG,16,2025_16_DEN_BUF,DEN,Test,2\n')
    result=check_game(session,feed,FileProvider(source))
    assert result['missing']==1 and result['fields']['forced_fumbles']=={'absent':1}
    assert result['reference']['events']==[dict(team='DEN',name='Test',total='1',matched=True,provider=None)]
    row=normalize(dict(player=dict(id=7),game=dict(id=42),team=dict(abbreviation='DEN'),
                       defensive_forced_fumbles=1,forced_fumbles=None,fumbles_recovered=1))
    report=rehearsal.analyze([row],{})
    assert report['missing_counts'][FORCED]==1
    assert report['forced_coverage']['fields']['defensive_forced_fumbles']=={'positive':1}
    assert report['forced_coverage']['fields']['forced_fumbles']=={'null':1}
    assert not db.exists()


def test_staging_postgame_checks(setup,tmp_path,monkeypatch):
    import rehearsal_verify as rv
    from updates import FileProvider
    db,clock,feed=setup
    monkeypatch.setattr(rv,'time',SimpleNamespace(time=lambda:clock.now))
    rec=rehearsal.Recorder(db)
    rec.start(2025,17,'42')
    path=tmp_path/'weekly.csv'
    source=FileProvider(path)
    rv.check(rec,source)
    assert rec.status()[0]['verification'] is None
    feed.status='Final'
    rec.tick()
    header='season,season_type,week,game_id,team,player_id,player_display_name,def_fumbles_forced,passing_yards\n'
    a='2025,REG,17,2025_17_DEN_BUF,DEN,a,Test,1,0\n'
    b='2025,REG,17,2025_17_DEN_BUF,BUF,b,Other,0,0\n'
    path.write_text(header+a)
    rv.check(rec,source)
    assert rec.status()[0]['verification']['first'] is None
    path.write_text(header+a+b)
    clock.now+=899
    rv.check(rec,source)
    assert rec.status()[0]['verification']['attempts']==1
    clock.now+=1
    rec=rehearsal.Recorder(db)
    rv.check(rec,source)
    data=rec.status()[0]['verification']
    assert data['first']==clock.now and data['report']['forces']==1
    assert data['report']['matched']==1 and data['report']['compared']==1
    assert any(d['field']=='def_fumbles_forced' and d['live'] is None for d in data['report']['differences'])
    clock.now+=900
    path.write_text(header+a+b+b)
    rv.check(rec,source)
    after=rec.status()[0]['verification']
    assert after['state'].endswith('failed') and after['report']==data['report']
    rec.stop(1)
    clock.now+=900
    rv.check(rec,source)
    assert rec.status()[0]['verification']==after and not db.exists()


def test_recheck_preserves_stopped_session(setup,tmp_path):
    from rehearsal_verify import recheck
    from updates import FileProvider
    db,clock,feed=setup
    rec=rehearsal.Recorder(db)
    rec.start(2025,17,'42')
    with pytest.raises(ValueError):
        recheck(rec,1)
    feed.status='Final/OT'
    rec.tick()
    rec.stop(1)
    before=rec.status()
    path=tmp_path/'post.csv'
    path.write_text('season,season_type,week,game_id,team,player_id,player_display_name,def_fumbles_forced,passing_yards\n'
                    '2025,REG,17,2025_17_DEN_BUF,DEN,a,Test,1,12\n'
                    '2025,REG,17,2025_17_DEN_BUF,BUF,b,Other,0,0\n')
    report=recheck(rec,1,FileProvider(path))
    assert report['matched']==1 and len(report['identities'])==1
    assert {d['field'] for d in report['differences'] if d['reference'] is not None}=={'passing_yards','def_fumbles_forced'}
    assert [d['field'] for d in report['differences'] if d['reference'] is None]==['def_tackles_solo']
    assert rec.status()==before and not db.exists()


def test_name_variants_require_review(tmp_path):
    from rehearsal_verify import compare
    from updates import FileProvider
    path=tmp_path/'post.csv'
    path.write_text('season,season_type,week,game_id,team,player_id,player_display_name,def_fumbles_forced,receptions\n'
                    '2026,REG,17,g_BAL_CIN,BAL,00-1,Matthew Hibner,0,3\n'
                    '2026,REG,17,g_BAL_CIN,CIN,00-2,Tedarrell Slaton,0,0\n')
    players={'1':dict(name='Matt Hibner',team='BAL',values={'receptions':3}),
             '2':dict(name='T.J. Slaton Jr.',team='CIN',values={})}
    def run():
        return compare(dict(year=2026,week=17,game=json.dumps(dict(away='BAL',home='CIN'))),
                       players,FileProvider(path))
    result=run()
    assert not result['differences'] and not result['matched']
    assert [i['provider_id'] for i in result['identities']]==['1','2']
    assert result['identities'][0]['evidence'][0]['live']=='3'
    players['3']=dict(name='Mark Hibner',team='BAL',values={})
    players['2']['team']='BAL'
    result=run()
    assert all(i['provider_id'] is None for i in result['identities'])
    assert len(result['live_only'])==3
