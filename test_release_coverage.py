import base64,json,tempfile,threading,unittest,urllib.request,urllib.error,re
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal as D
from staging import populate
from lifecycle import LifecycleStore
from scoreboard import save
from backend import conf
import server

class ReleaseCoverage(unittest.TestCase):
 def test_coverage_http(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db';populate(db);s=LifecycleStore(db)
   s.close('2099');s.reveal('2099');save(s,'2099',dict(game='test',round='WC',home='BUF',away='DEN',status='reported',home_score=21,away_score=10));s.db.close()
   with patch.multiple(server,DB=str(db),ADMIN='a'*32,STAGING='s'*24):
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
    def get(year='2099',token='a'*32,staging=True):
     headers={'X-BT-Authorization':'Bearer '+token}
     if staging:headers['Authorization']='Basic '+base64.b64encode(('tester:'+'s'*24).encode()).decode()
     try:
      with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/admin/coverage/{year}',headers=headers),timeout=5) as r:return r.status,json.load(r)
     except urllib.error.HTTPError as e:return e.code,None
    try:
     self.assertEqual(get(staging=False)[0],401);self.assertEqual(get(token='bad')[0],403);self.assertEqual(get('2024')[0],400)
     code,report=get();self.assertEqual(code,200);self.assertGreater(report['selected_missing_count'],0);self.assertFalse(report['provider_verified']);self.assertEqual(get()[1],report)
    finally:http.shutdown();http.server_close();t.join()
 def test_super_bowl_correction(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'test.db';populate(db);s=LifecycleStore(db);y='2099'
   try:
    s.close(y);s.reveal(y);entries=s.public(y);e=entries[0];p=e['picks']['AFC-O'];info=next(x for x in s.pool(y) if x['id']==p);team=info['team'];opponent=e['pred']['NFC'];field='receiving_yards'
    # Select a power player whose team was predicted by at least one owner.
    candidates=[(x,x['picks']['AFC-O']) for x in entries if x['picks']['AFC-O'].startswith(x['pred']['AFC']+'-')]
    self.assertTrue(candidates);e,p=candidates[0];team=e['pred']['AFC'];opponent=e['pred']['NFC']
    def record(n):s.record(y,'sb','SB',team,opponent,p,{field:n})
    record(100);before={x['name']:x for x in s.standings(y)};record(110);after={x['name']:x for x in s.standings(y)}
    for x in entries:
     slot=next((k for k,v in x['picks'].items() if v==p),None);delta=D('1.25') if slot and slot.startswith(('AFC','NFC')) else D(1) if slot else D(0);bonus=delta*D('.25') if x['pred']['AFC']==team else D(0);a,b=after[x['name']],before[x['name']]
     self.assertEqual(D(str(a['rounds']['SB']))-D(str(b['rounds']['SB'])),delta);self.assertEqual(D(str(a['bonus']))-D(str(b['bonus'])),bonus);self.assertEqual(D(str(a['total']))-D(str(b['total'])),delta+bonus)
     for r in ('WC','DIV','CONF'):self.assertEqual(a['rounds'][r],b['rounds'][r])
   finally:s.db.close()
