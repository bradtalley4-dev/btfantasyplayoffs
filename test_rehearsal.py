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
            for action in ('games','start','status','stop','download'):
                request(action,403,'')
            game=dict(year=2025,week=17,game='42')
            request('start',400,**game)
            request('start',confirmed=True,**game)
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
