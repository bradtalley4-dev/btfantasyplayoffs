import os
os.environ["BT_DEMO"]="0"
import base64,json,threading,time,unittest,urllib.request,urllib.error
from unittest.mock import patch
import server
from diagnostic_jobs import DiagnosticJobs

class IdentityJobHTTP(unittest.TestCase):
 def test_authenticated_start_and_recovery(self):
  jobs=DiagnosticJobs()
  with patch.multiple(server,ADMIN='a'*32,STAGING='s'*24,IDENTITY_JOBS=jobs), patch.object(server.POOL_APPROVAL,'snapshot',return_value={'season':2025,'players':[],'historical_games':[]}), patch.object(server.POOL_APPROVAL,'renew'), patch('registry_workflow.merged',return_value={}), patch('pool_identity.retrieve_preview',return_value={'suggestions':[]}):
   http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
   thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
   def request(action,data,token='a'*32):
    headers={'Content-Type':'application/json','X-BT-Authorization':'Bearer '+token,'Authorization':'Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()}
    req=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/admin/identity-job-{action}',data=json.dumps(data).encode(),headers=headers)
    try:
     with urllib.request.urlopen(req,timeout=5) as r: return r.status,json.load(r)
    except urllib.error.HTTPError as e: return e.code,json.loads(e.read() or b'{}')
   try:
    self.assertEqual(request('start',{},'bad')[0],403)
    code,body=request('start',{'draft_token':'test','auto_games':True}); self.assertEqual(code,202)
    for _ in range(100):
     code,status=request('status',{'job_id':body['job_id']}); self.assertEqual(code,200)
     if status['job']['state']=='complete': break
     time.sleep(.02)
    self.assertEqual(status['job']['state'],'complete')
    self.assertEqual(request('status',{})[1]['job']['result']['draft_token'],'test')
    self.assertEqual(request('status',{},'bad')[0],403)
   finally: http.shutdown(); http.server_close(); thread.join()
