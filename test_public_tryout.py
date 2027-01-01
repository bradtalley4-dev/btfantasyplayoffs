from contextlib import closing
from http.client import HTTPConnection
import json
import threading

import league
import public_tryout
from test_entry_rehearsal import pool


def test_public_practice_boundary(monkeypatch,tmp_path):
    monkeypatch.setenv('BT_DEMO','0')
    monkeypatch.setenv('BT_MODE','staging')
    import server
    path=tmp_path/'competition.db'
    monkeypatch.setattr(server,'DB',str(path))
    monkeypatch.setattr(server,'STAGING','test-secret')
    monkeypatch.setattr(server,'DEMO',False)
    monkeypatch.setattr(server,'LIMITER',server.RateLimiter())
    monkeypatch.setattr(league,'historical_pool',lambda:dict(pool(),excluded_players=[],warnings=[]))
    cache=public_tryout.RosterCache()
    cache.load()
    monkeypatch.setattr(public_tryout,'roster',cache)
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        def request(url,method='GET'):
            with closing(HTTPConnection(*http.server_address,timeout=5)) as conn:
                conn.request(method,url)
                r=conn.getresponse()
                return r.status,r.read().decode()
        try:
            code,html=request('/try?source=jan5')
            assert code==200 and 'rosterFields' in html
            for private in ('/api/', 'adminKey', 'inviteToken','submitOfficial','exportEntry','localStorage'):
                assert private not in html
            code,body=request('/try/players')
            assert code==200
            players=json.loads(body)
            assert len(players)==98 and all('weekly' not in p for p in players)
            assert all('reference_ppg' in p for p in players)
            for url in ('/','/try/other','/api/seasons','/practice/api/draft'):
                assert request(url)[0]==401
            for url in ('/try','/try/players','/api/submit','/api/draft'):
                assert request(url,'POST')[0]==401
            monkeypatch.setenv('BT_MODE','production')
            assert request('/try')[0]==401
            assert not path.exists()
        finally:
            http.shutdown()
