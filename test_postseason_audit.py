import json
import sqlite3
import threading
from contextlib import closing
from http.client import HTTPConnection

import pytest

from bdl_adapter import normalize
from diagnostic_jobs import DiagnosticJobs
from postseason_audit import audit, schedule
from updates import FileProvider


class Historical:
    def page(self, params, endpoint):
        assert endpoint == 'games' and params['postseason']=='true' and 'weeks[]' not in params
        game = dict(season=2025, postseason=True, id=1341307, week=5, status='Final',
                    visitor_team={'abbreviation':'SEA'}, home_team={'abbreviation':'NE'})
        if 'cursor' in params:
            return dict(data=[game], meta={})
        return dict(data=[dict(game, id=1286916, week=2, status='Final/OT',
                               visitor_team={'abbreviation':'BUF'}, home_team={'abbreviation':'DEN'})],
                    meta={'next_cursor':2})

    def game_stats(self, gid):
        def player(pid, name, team='SEA', **fields):
            return normalize(dict(player=dict(id=pid,last_name=name),game=dict(id=gid),
                                  team=dict(abbreviation=team),**fields))
        if gid=='1286916':
            return [player(3,'Returner','BUF',kick_return_touchdowns=1,fumbles_recovered=0)]
        return [player(1,'Nwosu',fumbles_touchdowns=1,interception_touchdowns=1),
                player(2,'Murphy',fumbles_recovered=1,fumbles_touchdowns=0)]


def test_audit(tmp_path):
    db=tmp_path/'db'
    with closing(sqlite3.connect(db)) as con:
        con.execute('CREATE TABLE reviewed_identity(provider, external_id, reference_id)')
        con.execute("INSERT INTO reviewed_identity VALUES ('bdl','2','murphy')")
        con.commit()
    before=db.read_bytes()
    csv=tmp_path/'ref.csv'
    csv.write_text('season,season_type,game_id,team,player_id,fumble_recovery_own,fumble_recovery_opp,def_tds,def_sacks\n'
                   '2025,POST,2025_22_SEA_NE,SEA,murphy,1,0,0,1\n'
                   '2025,POST,2025_22_SEA_NE,SEA,nwosu,0,0,1,0\n')
    r=audit(2025, db, lambda **kw:None, Historical(), FileProvider(csv))
    assert db.read_bytes()==before
    assert r['records']==3 and r['games'][0]['records']==1
    assert r['coverage']['fumble_recovery_opp']==dict(missing=1,zero=1,nonzero=1)
    assert [e['category'] for e in r['events']]==['special_teams_tds','def_tds','fumble_recovery_opp']
    assert r['events'][1]['overlap'] and len(r['events'][1]['signals'])==2
    c=r['comparison']
    assert c['matched']==1 and len(c['unresolved'])==2
    assert c['categories']['fumble_recovery_opp']['equal']==1
    assert c['differences'][0]['category']=='def_sacks'
    assert c['events'][1]['matched'] is False
    assert not r['provider_accuracy_verified']


def test_partial_and_duplicates(tmp_path):
    class Broken(Historical):
        def game_stats(self, gid):
            if gid=='1286916':
                raise RuntimeError('sensitive')
            return super().game_stats(gid)*2
    r=audit(2025,tmp_path/'missing',lambda **kw:None,Broken(),FileProvider(tmp_path/'missing'))
    assert r['records']==0 and r['comparison'] is None and 'sensitive' not in json.dumps(r)
    class Duplicate(Historical):
        def page(self,*args):
            page=super().page(*args)
            page['data']*=2
            return page
    with pytest.raises(ValueError):
        schedule(Duplicate(),2025)


def test_audit_api(tmp_path,monkeypatch):
    monkeypatch.setenv('BT_DEMO','0')
    import server
    path=tmp_path/'missing.db'
    for k,v in dict(STAGING='',ADMIN='admin',DB=str(path),AUDIT_JOBS=DiagnosticJobs()).items():
        monkeypatch.setattr(server,k,v)
    monkeypatch.setattr('postseason_audit.audit',lambda *args:dict(records=3))
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        def request(action,token='admin',year=2025):
            with closing(HTTPConnection('127.0.0.1',http.server_port,timeout=3)) as client:
                client.request('POST','/api/admin/postseason-audit',json.dumps(dict(action=action,season=year)),
                               {'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token})
                resp=client.getresponse()
                return resp.status,json.load(resp)
        try:
            for action in ('start','status','cancel'):
                assert request(action,'wrong')[0]==403
            assert request('start',year=2099)[0]==400
            assert request('start')[0]==202
            with server.DIAGNOSTIC_LOCK:
                pass
            assert request('status')[1]['job']['result']==dict(records=3)
            assert not path.exists()
        finally:
            http.shutdown()


def test_full_schedule_and_cancellation(tmp_path):
    from diagnostic_jobs import Cancelled

    class Playoffs(Historical):
        def page(self, params, endpoint):
            return dict(data=[dict(season=2025, postseason=True, id=i, week=week,
                                   status='Final/OT' if i in (7,9) else 'Final',
                                   visitor_team={'abbreviation':'BUF'}, home_team={'abbreviation':f'T{i}'})
                              for i,week in enumerate([1]*6+[2]*4+[3]*2+[5],1)],meta={})

        def game_stats(self, gid):
            return [normalize(dict(game=dict(id=gid), team=dict(abbreviation='BUF'), player=dict(id=123)))]

    path=tmp_path/'absent'
    report=audit(2025,path,lambda **kw:None,Playoffs(),FileProvider(path))
    assert report['records']==len(report['games'])==13
    assert report['comparison'] is None and not report['events']
    assert sum(g['status']=='Final/OT' for g in report['games'])==2

    def cancel(**fields):
        if fields.get('completed')==1:
            raise Cancelled()
    with pytest.raises(Cancelled):
        audit(2025,path,cancel,Playoffs(),FileProvider(path))
