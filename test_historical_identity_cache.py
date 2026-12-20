import unittest
from historical_identity_cache import HistoricalIdentityCache
from season_identity import retrieve_game_supplement

class CacheTest(unittest.TestCase):
    def test_expiry_copy_and_limit(self):
        now=[0]; c=HistoricalIdentityCache(ttl=10,limit=1,clock=lambda:now[0])
        c.put('a',[1]); c.get('a').append(2); self.assertEqual(c.get('a'),[1])
        c.put('b',[2]); self.assertIsNone(c.get('a')); now[0]=10; self.assertIsNone(c.get('b'))
    def test_retrieval_reuses_validated_only(self):
        class Client:
            calls=0
            def find_game(self,g): return '1'
            def game_stats(self,g):
                self.calls+=1
                return [dict(game_id=g,player_id='1',player_name='Test',team='BUF',position='QB')]
        c=HistoricalIdentityCache(); client=Client(); pool=[dict(id='a',name='Test',team='BUF',pos='QB')]; report={'suggestions':[]}
        args=(pool,report,['2025_19_BUF_JAX'])
        a=retrieve_game_supplement(*args,client=client,cache=c)
        b=retrieve_game_supplement(*args,client=client,cache=c)
        self.assertEqual(client.calls,1); self.assertEqual(b['cache_hits'],1); self.assertEqual(a['suggestions'],b['suggestions'])
        with self.assertRaises(ValueError): retrieve_game_supplement(pool,report,['2025_19_HOU_PIT'],client=client,cache=c)
        self.assertIsNone(c.get('2025_19_HOU_PIT'))
