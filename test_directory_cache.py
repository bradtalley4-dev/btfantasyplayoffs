import unittest
from historical_identity_cache import HistoricalIdentityCache
from pool_identity import retrieve_preview

class DirectoryCacheTest(unittest.TestCase):
    def test_cache_scope_and_recompute(self):
        class Client:
            calls=0
            def players(self,ids):
                self.calls+=1
                return [dict(player_id='1',player_name='Test',team='BUF',position='QB')]
        c=Client(); cache=HistoricalIdentityCache(); pool=[dict(id='a',name='Test',team='BUF',pos='QB')]
        a=retrieve_preview(pool,['2','1'],client=c,cache=cache)
        b=retrieve_preview(pool,['1','2'],{'1':'a'},client=c,cache=cache)
        self.assertFalse(a['directory_cache_hit']); self.assertTrue(b['directory_cache_hit'])
        self.assertEqual(b['retained'],['1']); self.assertEqual(c.calls,1)
        retrieve_preview(pool,['3'],client=c,cache=cache); self.assertEqual(c.calls,2)
    def test_failed_or_empty_not_cached(self):
        class Client:
            def players(self,ids): raise ValueError('failed')
        cache=HistoricalIdentityCache()
        with self.assertRaises(ValueError): retrieve_preview([],['1'],client=Client(),cache=cache)
        self.assertIsNone(cache.get(('1',)))
        class Empty:
            def players(self,ids): return []
        retrieve_preview([],['1'],client=Empty(),cache=cache)
        self.assertIsNone(cache.get(('1',)))
