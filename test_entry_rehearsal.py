import json
import threading
from contextlib import closing
from http.client import HTTPConnection

import entry_rehearsal
import league
from backend import digest

TEAMS='BUF NE JAX LAC HOU PIT GB CHI LAR CAR PHI SF DEN SEA'.split()


def pool():
    players=[]
    for t in TEAMS:
        for pos in ['QB','RB','WR','TE','LB','DL','DB']:
            hunter=(t,pos)==('JAX','WR')
            players.append(dict(id=t+pos,team=t,pos=pos,name='Travis Hunter' if hunter else t+' '+pos,
                                status=('IR' if hunter else 'ACT'),
                                weekly=[dict(week=1,team=t,opponent='NYG',missing=[],values={'receptions':'2'})]))
    return dict(players=players,teams=TEAMS)


def selections():
    picks={t+'-D':t+'DB' for t in TEAMS}
    for t,p in zip(TEAMS,'QB QB WR QB RB RB RB RB WR WR WR WR TE TE'.split()):
        picks[t+'-O']=t+p
    return dict(picks=dict(picks,**{'AFC-O':'BUFTE','AFC-D':'BUFLB','NFC-O':'GBQB','NFC-D':'GBLB'}),
                pred=dict(AFC='BUF',NFC='GB'))


def test_practice_http(tmp_path,monkeypatch):
    monkeypatch.setenv("BT_DEMO","0")
    import server
    monkeypatch.setenv('BT_MODE','staging')
    monkeypatch.setattr(server,'DEMO',False)
    monkeypatch.setattr(server,'ADMIN','secret')
    monkeypatch.setattr(server,'STAGING','')
    monkeypatch.setattr(server,'LIMITER',server.RateLimiter())
    db=tmp_path/'competition.db'
    monkeypatch.setattr(server,'DB',str(db))
    monkeypatch.setattr(league,'historical_pool',pool)
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        def call(path,token,body=None,status=200):
            with closing(HTTPConnection('127.0.0.1',http.server_port,timeout=5)) as c:
                c.request('GET' if body is None else 'POST',path,json.dumps(body) if body is not None else None,
                          {'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token})
                response=c.getresponse()
                data=json.load(response)
                assert response.status==status,data
                return data
        try:
            start='/api/admin/entry-rehearsal'
            prefix='/practice/api/'
            tour='/api/admin/commissioner-rehearsal'
            monkeypatch.setattr('commissioner_rehearsal.start',lambda: dict(players=462))
            call(tour,'bad',{},403)
            assert call(tour,'secret',{})==dict(players=462)
            call(start,'bad',{},403)
            injury='/api/admin/injury-rehearsal'
            call(injury,'bad',dict(action='start'),403)
            demo=call(injury,'secret',dict(action='start'))
            jo,lee=[i['token'] for i in demo['invitations']]
            view=call(injury,'secret',dict(session=jo))
            wc=view['games'][0]
            assert wc['round']=='WC' and wc['opened']
            change=dict(season='2026',game='WC',player='BUFDL',target='BUFDB',
                        kickoff=wc['kickoff'],confirmed=True,action='request')
            call(prefix+'insurance',jo,change)
            view=call(injury,'secret',dict(session=jo))
            pending=next(e for pick in view['games'][0]['affected'] for e in pick['entries']
                         if e['choice'].get('state')=='requested')
            approve=dict(change,action='approve',name='Jo',session=jo,source='website',
                         inactive=True,active=True,announced=wc['kickoff']-7200,previous=pending['choice']['at'])
            call(injury,jo,approve,403)
            call(injury,'secret',approve)
            assert call(prefix+'me',jo)['receipt']['picks']['BUF-D']=='BUFDB'
            assert call(prefix+'me',lee)['receipt']['picks']['BUF-D']=='BUFDL'
            result=call(injury,'secret',dict(session=jo,action='finish',confirmed=True))
            assert result['entries'][0]['total']==40
            data=call(start,'secret',{})
            a,b=[i['token'] for i in data['invitations']]
            call(injury,'secret',dict(session=a),403)
            call(prefix+'me','other',status=403)
            call(prefix+'admin/close',a,{},403)
            assert call(prefix+'me',a)['name']=='Practice Alex'
            assert call(prefix+'rules/2026',a)['rules']['WR']['receptions']==1
            hunter=next(p for p in call(prefix+'pool/2026',a) if p['id']=='JAXWR')
            assert hunter['positions']==['WR','DB'] and hunter['status']=='IR'
            picks=selections()
            call(prefix+'draft',a,dict(picks,revision=0))
            assert call(prefix+'draft',a)['picks']==picks['picks']
            assert not call(prefix+'draft',b)['picks']
            bad=selections()
            bad['picks']['JAX-D']='JAXWR'
            call(prefix+'submit',a,bad,400)
            call(prefix+'submit',a,picks,201)
            assert call(prefix+'me',a)['receipt']['picks']==picks['picks']
            assert not call(prefix+'me',b)['submitted']
            call(prefix+'league/chat',a,dict(season='2026',action='send',body='Hello'))
            chat=call(prefix+'league/chat',b,dict(season='2026'))
            assert chat['messages'][0]['name']=='Practice Alex'
            monkeypatch.setenv('BT_MODE','production')
            call(injury,'secret',dict(action='start'),403)
            call(tour,'secret',{},403)
            call(start,'secret',{},403)
            call(prefix+'me',a,status=403)
            monkeypatch.setenv('BT_MODE','staging')
            entry_rehearsal.expire([digest(i) for i in (a,b,jo,lee)])
            call(prefix+'me',a,status=403)
            assert not db.exists()
        finally:
            http.shutdown()
