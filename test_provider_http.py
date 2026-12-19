import os,tempfile,threading,unittest,json,base64,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
os.environ['BT_DEMO']='0'
import server
from staging import populate

class ProviderHTTP(unittest.TestCase):
 def test_private_read_only_diagnostic(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db'; populate(db)
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24):
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
    thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
    def request(token='a'*32,staging=True):
     headers={'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token}
     if staging: headers['Authorization']='Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()
     req=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/admin/provider-compare',data=json.dumps(dict(year=2025,game='2025_19_BUF_JAX',provider_game='',player_map={})).encode(),headers=headers)
     try:
      with urllib.request.urlopen(req,timeout=5) as r: return r.status,json.load(r)
     except urllib.error.HTTPError as e: return e.code,json.loads(e.read() or b'{}')
    try:
     with patch('provider_workflow.run',return_value={'official_database_changed':False}) as run:
      self.assertEqual(request(staging=False)[0],401)
      self.assertEqual(request(token='bad')[0],403); run.assert_not_called()
      before=db.read_bytes()
      self.assertEqual(request(),(200,{'official_database_changed':False}))
      run.assert_called_once_with(2025,'2025_19_BUF_JAX','',{})
      self.assertEqual(db.read_bytes(),before)
      with server.DIAGNOSTIC_LOCK: self.assertEqual(request()[0],429)
      run.side_effect=RuntimeError('private detail'); code,body=request(); self.assertEqual(code,503); self.assertNotIn('private detail',str(body))
      run.side_effect=None; self.assertEqual(request()[0],200)
    finally: http.shutdown(); http.server_close(); thread.join()
