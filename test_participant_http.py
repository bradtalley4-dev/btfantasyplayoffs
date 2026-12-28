import os, tempfile, threading, unittest, json, base64, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import patch
os.environ['BT_DEMO']='0'
import server
from staging import populate
from lifecycle import LifecycleStore
from browser_test import create_completed

class ParticipantHTTP(unittest.TestCase):
 def test_management_routes(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'db'; populate(db,1)
   s=LifecycleStore(db); completed=create_completed(s,'private'); s.db.close()
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24,LIMITER=server.RateLimiter()):
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
    thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
    def req(path,body=None,token='a'*32):
     headers={'Authorization':'Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode(),'X-BT-Authorization':'Bearer '+token,'Content-Type':'application/json'}
     r=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/'+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
     try:
      with urllib.request.urlopen(r,timeout=5) as f: return f.status,json.load(f)
     except urllib.error.HTTPError as e: return e.code,json.load(e)
    def admin(action,**body): return req('admin/'+action,dict(season='2099',confirmed=True,**body))
    try:
     self.assertEqual(req('admin/status/2099',token='bad')[0],403)
     self.assertEqual(req('admin/bulk-invite',{'season':'2099','names':['Alice']})[0],400)
     code,data=admin('bulk-invite',names=['Alice','Bob']); self.assertEqual(code,201)
     old=data['invitations'][0]['token']
     self.assertEqual(admin('bulk-invite',names=['Charlie','alice'])[0],409)
     chat={'season':'2099','action':'read'}
     self.assertEqual(req('league/chat',chat,old)[0],200)
     for action in ('close','reveal','recover-entry','rotate-invite','bulk-invite','rename-participant','deadline'):
      self.assertEqual(req('admin/'+action,{'season':'2099','confirmed':True},old)[0],403)
     self.assertEqual(admin('reveal')[0],400)
     self.assertEqual(req('dashboard/2099',token=old)[1]['entries'],[])
     draft={'picks':{'BUF-O':'BUF-QB-1'},'pred':{'AFC':'BUF'},'revision':0}
     self.assertEqual(req('draft',draft,old)[0],200)
     self.assertEqual(req('draft',token=data['invitations'][1]['token'])[1]['picks'],{})
     code,data=admin('rotate-invite',name='Alice'); self.assertEqual(code,200); new=data['token']
     self.assertEqual(req('me',token=old)[0],403)
     self.assertEqual(req('draft',token=new)[1],dict(draft,revision=1))
     self.assertEqual(req('league/chat',chat,old)[0],403)
     self.assertEqual(req('league/chat',chat,new)[0],200)
     self.assertEqual(req('draft',dict(draft,revision=1),old)[0],403)
     self.assertEqual(admin('rename-participant',name='Bob',new_name='Robert')[0],200)
     rows=req('admin/status/2099')[1]['participants']; self.assertNotIn('Charlie',[r['name'] for r in rows]); self.assertEqual(next(r for r in rows if r['name']=='Alice')['status'],'In progress')
     self.assertTrue(all(set(r)=={'name','submitted','status'} for r in rows))
     before=req('me',token=completed['token'])[1]['receipt']
     self.assertEqual(admin('close')[0],200)
     self.assertEqual(admin('bulk-invite',names=['Late'])[0],400)
     self.assertEqual(req('draft',dict(draft,revision=1),new)[0],400)
     self.assertEqual(req('dashboard/2099',token=new)[1]['entries'],[])
     code,data=admin('recover-entry',name=completed['name']); self.assertEqual(code,200)
     self.assertEqual(req('me',token=completed['token'])[0],403)
     self.assertEqual(req('me',token=data['token'])[1]['receipt'],before)
     self.assertEqual(req('league/chat',chat,completed['token'])[0],403)
     self.assertEqual(req('league/chat',chat,data['token'])[0],200)
     self.assertEqual(admin('reveal')[0],200)
     published=req('dashboard/2099',token=new)[1]['entries']
     self.assertEqual(len(published),2)
     self.assertNotIn('Alice',[entry['name'] for entry in published])
    finally: http.shutdown(); http.server_close(); thread.join()
