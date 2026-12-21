import unittest
from bdl_adapter import Client
from pool_identity import retrieve_preview
from historical_identity_cache import HistoricalIdentityCache

class DirectoryProgressTest(unittest.TestCase):
    def test_pages_and_cache(self):
        class Fake(Client):
            def __init__(self): self.calls=0
            def page(self,params,endpoint):
                self.calls+=1
                return {'data':[{'id':self.calls,'first_name':'Test','last_name':str(self.calls),'team':{'id':1,'abbreviation':'BUF'},'position':'QB'}],'meta':{'next_cursor':1 if self.calls==1 else None}}
        c=Fake(); cache=HistoricalIdentityCache(); events=[]
        retrieve_preview([],['1'],client=c,cache=cache,progress=lambda **kw:events.append(kw))
        self.assertEqual(events[:2],[dict(directory_pages=1,directory_records=1),dict(directory_pages=2,directory_records=2)])
        events.clear()
        retrieve_preview([],['1'],client=c,cache=cache,progress=lambda **kw:events.append(kw))
        self.assertEqual(events,[dict(directory_records=2,directory_cache_hit=True)])
        self.assertEqual(c.calls,2)
    def test_callback_interrupts(self):
        class Fake(Client):
            def __init__(self): pass
            def page(self,params,endpoint): return {'data':[],'meta':{'next_cursor':1}}
        def stop(**kw): raise RuntimeError('cancel')
        cache=HistoricalIdentityCache()
        with self.assertRaises(RuntimeError): retrieve_preview([],['1'],client=Fake(),cache=cache,progress=stop)
        self.assertIsNone(cache.get(('1',)))
