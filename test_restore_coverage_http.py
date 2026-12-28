import base64,csv,json,tempfile,threading,unittest,urllib.request,urllib.error,shutil
from pathlib import Path
from unittest.mock import patch
import server
from pool_draft import DraftApproval
from scoring import BASE
from staging import populate

class RestoreCoverageHTTP(unittest.TestCase):
 def test_restore_preview_audit(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db'; populate(db)
   source=Path(tmp)/'reference.csv'
   pool=[dict(id='00-'+str(i),name=str(i),team='BUF',pos='QB') for i in range(3)]
   rows=[dict.fromkeys(BASE,'0') for _ in pool]
   for r,p in zip(rows,pool): r.update(season='2025',season_type='POST',game_id='g',player_id=p['id'],team='BUF',passing_tds='1')
   with source.open('w') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24,POOL_APPROVAL=DraftApproval()),patch('pool_draft.download_draft',return_value=dict(season='2025',teams=['BUF'],players=pool)),patch('updates.HTTPSProvider.fetch',side_effect=lambda dest:shutil.copyfile(source,dest)) as fetch:
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler); thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
    def req(route,body):
     r=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/admin/'+route,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','X-BT-Authorization':'Bearer '+'a'*32,'Authorization':'Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()})
     try:
      with urllib.request.urlopen(r,timeout=5) as f:return f.status,json.load(f)
     except urllib.error.HTTPError as e:return e.code,json.load(e)
    try:
     code,d=req('pool-draft',dict(year=2025,week=18)); self.assertEqual(code,200); body=dict(draft_token=d['draft_token'])
     self.assertEqual(req('historical-identity-coverage',body)[0],400); fetch.assert_not_called()
     mapping={'1':'00-0','2':'00-1'}
     self.assertEqual(req('identity-restore',dict(mapping=mapping,confirmed=True)),(200,dict(approved=True,new=2,reviewed=2,verified_existing=2)))
     code,d=req('pool-draft',dict(year=2025,week=18)); self.assertEqual(code,200)
     code,a=req('historical-identity-coverage',dict(draft_token=d['draft_token'])); self.assertEqual(code,200); self.assertEqual((a['registry_count'],a['mapped_players'],a['mapped_scoring_rows'],a['scoring_rows']),(2,2,2,3))
    finally: http.shutdown();http.server_close();thread.join()
