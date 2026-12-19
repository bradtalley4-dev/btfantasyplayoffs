import os,tempfile,threading,unittest,base64,json,urllib.request,urllib.error,sqlite3
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
os.environ['BT_DEMO']='0'
import server
from staging import populate
class BackupHTTP(unittest.TestCase):
 def test_download(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'live.db'; populate(db)
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24):
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler); t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
    def req(path,body=None,token='a'*32,staging=True):
     h={'X-BT-Authorization':'Bearer '+token,'Content-Type':'application/json'}
     if staging:h['Authorization']='Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()
     try:
      with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/admin/'+path,data=json.dumps(body).encode() if body is not None else None,headers=h),timeout=5) as r:return r.status,r.read()
     except urllib.error.HTTPError as e:return e.code,e.read()
    try:
     self.assertEqual(req('backup-download',{'confirmed':True},staging=False)[0],401)
     self.assertEqual(req('backup-download',{'confirmed':True},token='bad')[0],403)
     self.assertEqual(req('backup-download',{})[0],400)
     self.assertEqual(req('backup-status',token='bad')[0],403)
     self.assertEqual(req('backup-status')[0],200)
     code,data=req('backup-download',{'confirmed':True});self.assertEqual(code,200)
     out=Path(tmp)/'download.db';out.write_bytes(data)
     with closing(sqlite3.connect(out)) as c,closing(sqlite3.connect(db)) as live:
      self.assertEqual(c.execute('pragma integrity_check').fetchone(),('ok',));self.assertEqual(list(c.iterdump()),list(live.iterdump()))
    finally:http.shutdown();http.server_close();t.join()
