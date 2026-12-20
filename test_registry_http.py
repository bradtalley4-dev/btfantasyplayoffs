import tempfile,threading,unittest,json,base64,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import server
from staging import populate
class RegistryHTTP(unittest.TestCase):
 def test_approval_and_reuse(self):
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
     body=dict(external='123',reference='00-123',confirmed=True)
     self.assertEqual(req('provider-identities',body,'bad')[0],403)
     self.assertEqual(req('provider-identities',dict(body,confirmed=False))[0],400)
     self.assertEqual(req('provider-identities',body)[0],200)
     self.assertEqual(req('provider-identities',dict(body,external='456'))[0],400)
     with patch('provider_workflow.run',return_value={}) as run:
      self.assertEqual(req('provider-compare',dict(year=2025,game='2025_19_BUF_JAX',provider_game='',player_map={},reuse_approved=True))[0],200)
      run.assert_called_once_with(2025,'2025_19_BUF_JAX','',{'123':'00-123'})
    finally:http.shutdown();http.server_close();thread.join()
