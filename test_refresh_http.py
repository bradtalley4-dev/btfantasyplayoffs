import os,tempfile,threading,unittest,json,base64,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
os.environ['BT_DEMO']='0'
import server
from staging import populate
from lifecycle import LifecycleStore

class RefreshHTTP(unittest.TestCase):
 def test_refresh_endpoint(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db'; populate(db)
   s=LifecycleStore(db)
   # Use a real-year identifier for endpoint validation, with an isolated fictional pool.
   s.new_season('2025', 2000000000, 'BAL BUF CIN DEN HOU KC PIT ATL CHI DAL DET GB PHI SEA'.split(), s.pool("2099"))
   s.db.close()
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24):
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
    thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
    def request(body,token='a'*32,staging=True):
     headers={'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token}
     if staging: headers['Authorization']='Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()
     req=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/admin/refresh-stats',data=json.dumps(body).encode(),headers=headers)
     try:
      with urllib.request.urlopen(req,timeout=5) as r: return r.status,json.load(r)
     except urllib.error.HTTPError as e: return e.code,json.loads(e.read() or b'{}')
    try:
     with patch('active_updates.poll',return_value={'records':1}) as poll:
      self.assertEqual(request({'season':'2025'},staging=False)[0],401)
      self.assertEqual(request({'season':'2025'},token='bad')[0],403)
      self.assertEqual(request({'season':'2099'})[0],400)
      self.assertEqual(request({'season':'2024'})[0],400)
      self.assertEqual(request({'season':'2025'}),(200,{'waiting_for_lock':True})); poll.assert_not_called()
      s=LifecycleStore(db); s.close('2025'); s.db.close()
      self.assertEqual(request({'season':'2025'}),(200,{'records':1})); poll.assert_called_once()
      poll.side_effect=OSError('offline'); self.assertEqual(request({'season':'2025'})[0],503)
    finally: http.shutdown(); http.server_close(); thread.join()
if __name__=='__main__': unittest.main()
