from contextlib import closing
from http.client import HTTPConnection
import gzip
import json
import threading

from test_practice_field import fixture
import public_tryout


def test_public_practice_boundary(monkeypatch,tmp_path):
    monkeypatch.setenv('BT_DEMO','0')
    monkeypatch.setenv('BT_MODE','staging')
    import server
    path=tmp_path/'competition.db'
    monkeypatch.setattr(server,'DB',str(path))
    monkeypatch.setattr(server,'STAGING','test-secret')
    monkeypatch.setattr(server,'DEMO',False)
    monkeypatch.setattr(server,'LIMITER',server.RateLimiter())
    monkeypatch.setattr(public_tryout,"current_roster",lambda:fixture(tmp_path))
    cache=public_tryout.RosterCache()
    cache.load()
    monkeypatch.setattr(public_tryout,'roster',cache)
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        def request(url,method='GET'):
            with closing(HTTPConnection(*http.server_address,timeout=5)) as conn:
                conn.request(method,url)
                r=conn.getresponse()
                body=r.read()
                if r.getheader('Content-Encoding')=='gzip':
                    body=gzip.decompress(body)
                return r.status,body.decode()
        try:
            code,html=request('/try?source=jan5')
            assert code==200 and 'rosterFields' in html
            assert 'Pick two (2) Super Bowl teams, four (4) Power Players. and twenty-eight (28) standard players.' in html
            for url in ('/rules','/winnings','/signup','/try?view=rules'):
                assert request(url)[0]==200
            assert 'href="/rules">Rules' in html and 'href="/signup">Sign Up' in html
            assert 'href="https://btforms.fillout.com/ffp27"' in html
            assert 'Injury Insurance' in html and '/* SEASON_POINTS */' not in html
            code,body=request("/try/players?full=1")
            snapshot=json.loads(body)
            assert code==200 and snapshot["stats_week"]==17 and len(snapshot["players"])==98
            assert snapshot["weekly"]["BUFRB"]["weekly"][0]["points"]==10
            for private in ('/api/', 'adminKey', 'inviteToken','submitOfficial','exportEntry','localStorage'):
                assert private not in html
            code,body=request('/try/players')
            assert code==200
            players=json.loads(body)
            assert len(players)==98 and all('weekly' not in p for p in players)
            assert all('reference_ppg' in p for p in players)
            assert 'addWeeklyButtons' in html and 'Weekly scores' in html
            code,body=request('/try/weekly')
            details=json.loads(body)
            assert code==200 and set(details)=={p['id'] for p in players}
            assert set(details['BUFQB'])=={'weights','weekly','reference_games'}
            assert details['BUFQB']['weekly'][0]['points']==2
            for url in ('/','/try/other','/api/seasons','/practice/api/draft'):
                assert request(url)[0]==401
            for url in ('/rules','/winnings','/signup','/try','/try/players','/try/weekly','/api/submit','/api/draft'):
                assert request(url,'POST')[0]==401
            monkeypatch.setenv('BT_MODE','production')
            assert request('/try')[0]==401
            assert request('/try/weekly')[0]==401
            assert not path.exists()
        finally:
            http.shutdown()


def test_refresh_failure_retains_previous_snapshot(monkeypatch,tmp_path):
    monkeypatch.setattr(public_tryout,'current_roster',lambda:fixture(tmp_path))
    cache=public_tryout.RosterCache()
    cache.load()
    code,saved=cache.get('snapshot')
    assert code==200
    def unavailable():
        raise OSError('Offline')
    monkeypatch.setattr(public_tryout,'current_roster',unavailable)
    cache.load()
    assert cache.get('snapshot')==(200,saved)
