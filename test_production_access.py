import json
import threading
from http.client import HTTPConnection

import pytest
from access_policy import invitation_mode
from lifecycle import LifecycleStore
from staging import populate


def test_explicit_mode():
    assert not invitation_mode({})
    env = dict(BT_ACCESS='invitation', BT_ADMIN='a'*32, BT_MODE='production')
    assert invitation_mode(env)
    for change in [dict(BT_MODE='staging'), dict(BT_ADMIN=''), dict(BT_ACCESS='typo'),
                   dict(BT_STAGING_SECRET='a'*32)]:
        with pytest.raises(SystemExit):
            invitation_mode({**env, **change})


def test_invitation_boundary(tmp_path, monkeypatch):
    monkeypatch.setenv("BT_DEMO", "0")
    import server
    path = tmp_path/'league.db'
    populate(path, 1)
    store = LifecycleStore(path)
    pool = store.pool('2099')
    store.new_season('2098', store.state('2099')[0], sorted({p['team'] for p in pool}), pool)
    other = store.invite('2098', 'Carol')
    alice = store.invite('2099','Alice')
    bob = store.invite('2099','Bob')
    admin = 'a'*32
    for name, value in dict(DB=str(path), INVITATION=True, STAGING='', ADMIN=admin,
                            LIMITER=server.RateLimiter()).items():
        monkeypatch.setattr(server, name, value)
    monkeypatch.setenv('BT_MODE','production')
    http = server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
    thread = threading.Thread(target=http.serve_forever,daemon=True)
    thread.start()

    def request(route, token='', body=None):
        conn = HTTPConnection('127.0.0.1', http.server_port, timeout=5)
        try:
            conn.request('GET' if body is None else 'POST', '/api/'+route,
                         None if body is None else json.dumps(body),
                         {'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token})
            response = conn.getresponse()
            return response.status, json.load(response)
        finally:
            conn.close()

    try:
        for route in ('seasons','me','draft','history','admin/backup-status','admin/session'):
            assert request(route)[0] == 403
        for resource in ('pool','research','rules','scoreboard','update-status','dashboard',
                         'public','standings','provisional-standings'):
            assert request(resource+'/2099')[0] == 403
            assert request(resource+'/2098',alice)[0] == 403
            assert request(resource+'/2099',alice)[0] == 200
        assert request('seasons',alice)[1] == [{'season':'2099','archived':False}]
        assert request('seasons',other)[1] == [{'season':'2098','archived':False}]
        assert len(request('seasons',admin)[1]) == 2
        assert request('history',alice)[0] == 403
        assert request('admin/session',alice)[0] == 403
        assert request('admin/session',admin)[0] == 200
        assert request('admin/backup-download',alice,{})[0] == 403
        assert request('admin/rehearsal',admin,{})[0] == 403
        assert request('league/chat',alice,dict(season='2098',action='read'))[0] == 403
        assert request('league/chat',alice,dict(season='2099',action='read'))[0] == 200
        draft = dict(picks={'BUF-O':'BUF-QB-1'},pred={},revision=0)
        assert request('draft',alice,draft)[0] == 200
        assert request('draft',bob)[1]['picks'] == {}
        new = store.rotate_invitation('2099','Alice')
        assert request('draft',new)[1]['picks'] == draft['picks']
        store.close('2099')
        assert request('dashboard/2099',new)[1]['entries'] == []
        store.reveal('2099')
        assert len(request('dashboard/2099',new)[1]['entries']) == 1
        assert request('dashboard/2099',other)[0] == 403
        for route in ('me','seasons','dashboard/2099','public/2099','draft'):
            assert request(route,alice)[0] == 403
        assert request('league/chat',alice,dict(season='2099',action='read'))[0] == 403
    finally:
        http.shutdown()
        http.server_close()
        thread.join()
        store.db.close()
