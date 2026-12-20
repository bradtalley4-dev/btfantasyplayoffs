import tempfile,threading,unittest,json,base64,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import server
from staging import populate
class PublicationHTTP(unittest.TestCase):
 def test_publication_auth(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db';populate(db)
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24):
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
    def req(route,body,token='a'*32):
     r=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/admin/'+route,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token,'Authorization':'Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()})
     try:
      with urllib.request.urlopen(r,timeout=5) as f:return f.status,json.load(f)
     except urllib.error.HTTPError as e:return e.code,json.loads(e.read() or b'{}')
    try:
     body=dict(season='2099',game='game')
     self.assertEqual(req('game-publication-preview',body,'bad')[0],403)
     self.assertEqual(req('game-publication',body,'bad')[0],403)
     self.assertEqual(req('game-publication-preview',body)[0],400)
     self.assertEqual(req('game-publication',body)[0],400)
     with patch('official_publication.inspect',return_value={'ready':True}) as inspect:
      self.assertEqual(req('game-publication-preview',body)[0],200)
      inspect.assert_called_once()
     with patch('official_publication.publish',return_value={'changed':1}) as publish:
      self.assertEqual(req('game-publication',dict(body,token='abc',confirmed=True,coverage_reviewed=True,reason='reviewed'))[0],200)
      self.assertEqual(publish.call_args.kwargs,dict(confirmed=True,coverage_reviewed=True,reason='reviewed'))
    finally:http.shutdown();http.server_close();thread.join()

 def test_real_publication(self):
  from lifecycle import LifecycleStore
  from reconciliation_store import ReviewStore
  from scoreboard import save
  from scoring import BASE
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db';populate(db);s=LifecycleStore(db);y='2099';g='game'
   s.close(y);s.reveal(y);p=s.public(y)[0]['picks']['BUF-O']
   save(s,y,dict(game=g,round='WC',home='BUF',away='DEN',status='final',home_score=20,away_score=10));s.db.close()
   r=ReviewStore(db);v=dict.fromkeys(BASE,0);v['rushing_yards']=100;r.stage(y,g,p,v,v);r.close()
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24):
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
    def req(route,body=None):
     headers={'Content-Type':'application/json','X-BT-Authorization':'Bearer '+'a'*32,'Authorization':'Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()}
     with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/'+route,data=None if body is None else json.dumps(body).encode(),headers=headers),timeout=5) as f:return json.load(f)
    try:
     body=dict(season=y,game=g);before=req('dashboard/'+y);self.assertFalse(before['leaders'])
     preview=req('admin/game-publication-preview',body);self.assertTrue(preview['ready'])
     result=req('admin/game-publication',dict(body,token=preview['token'],confirmed=True,coverage_reviewed=True,reason='Synthetic box score review'));self.assertEqual(result['changed'],1)
     after=req('dashboard/'+y);self.assertEqual(after['leaders'][0]['id'],p);self.assertEqual(after['leaders'][0]['score'],10)
    finally:http.shutdown();http.server_close();thread.join()
