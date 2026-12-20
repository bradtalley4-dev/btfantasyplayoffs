import unittest,io,json,urllib.error
from bdl_adapter import Client,normalize

def row(i=1): return {'player':{'id':i,'position':'LB'},'game':{'id':7},'team':{'abbreviation':'BUF'},'total_tackles':5,'solo_tackles':3,'passing_yards':0}
class AdapterTest(unittest.TestCase):
 def client(self,pages):
    calls=[]; sleeps=[]
    def open_(req,timeout):
        calls.append(req); p=pages.pop(0)
        if isinstance(p,Exception): raise p
        return io.BytesIO(json.dumps(p).encode())
    return Client('test-key',opener=open_,sleep=sleeps.append,clock=lambda:0),calls,sleeps
 def test_null(self):
    s=normalize(row())['stats']; self.assertEqual(s['passing_yards'],'0'); self.assertEqual(s['def_tackle_assists'],'2'); self.assertIsNone(s['def_tds']); self.assertIsNone(s['fumble_recovery_opp']); self.assertIsNone(s['receiving_yards'])
 def test_pages(self):
    c,calls,sleeps=self.client([{'data':[row()],'meta':{'next_cursor':2}},{'data':[row(2)],'meta':{}}]); self.assertEqual(len(c.game_stats(7)),2); self.assertIn('cursor=2',calls[1].full_url); self.assertEqual(calls[0].get_header('Authorization'),'test-key'); self.assertIn(12,sleeps)
 def test_duplicate(self):
    c,_,_=self.client([{'data':[row(),row()],'meta':{}}]); self.assertRaises(ValueError,c.game_stats,7)
 def test_retry(self):
    c,_,_=self.client([urllib.error.HTTPError('',429,'',{'Retry-After':'15'},None),{'data':[row()],'meta':{}}]); self.assertEqual(len(c.game_stats(7)),1)
 def test_auth_failure(self):
    c,calls,_=self.client([urllib.error.HTTPError('',401,'',{},None)]); self.assertRaisesRegex(RuntimeError,'401',c.game_stats,7); self.assertEqual(len(calls),1)
 def test_cursor_loop(self):
    c,_,_=self.client([{'data':[],'meta':{'next_cursor':2}}]*2); self.assertRaises(ValueError,c.game_stats,7)
 def test_player_pages(self):
    p={'id':1,'first_name':'James','last_name':'Cook','position':'RB','team':{'id':2,'abbreviation':'BUF'}}
    c,calls,_=self.client([{'data':[p],'meta':{'next_cursor':2}},{'data':[{**p,'id':3}],'meta':{}}]); self.assertEqual(len(c.players([2])),2); self.assertIn('/players?',calls[0].full_url); self.assertIn('team_ids%5B%5D=2',calls[0].full_url)
    c,_,_=self.client([{'data':[p],'meta':{}}]); self.assertRaises(ValueError,c.players,[3])
