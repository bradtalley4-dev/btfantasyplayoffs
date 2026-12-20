import unittest
from pool_identity import preview
class PoolIdentityTest(unittest.TestCase):
    def test_preview(self):
        pool=[dict(id='a',name='James Cook III',team='BUF',pos='RB'),dict(id='b',name='Other',team='JAX',pos='LB')]
        p=dict(player_id='1',player_name='James Cook',team='BUF',position='Running Back')
        r=preview(pool,[p]); self.assertEqual(r['suggestions'][0]['reference_id'],'a'); self.assertFalse(r['approved']); self.assertEqual(len(r['uncovered_pool']),1)
        self.assertFalse(preview(pool,[p,{**p,'player_id':'2'}])['suggestions'])
        self.assertFalse(preview(pool,[{**p,'position':'Quarterback'}])['suggestions'])
        self.assertEqual(preview(pool,[p],{'1':'a'})['retained'],['1'])
        self.assertFalse(preview(pool,[p],{'2':'a'})['suggestions'])

    def test_position_disambiguation(self):
        pool=[dict(id='a',name='Same Name',team='BUF',pos='RB')]
        p=dict(player_id='1',player_name='Same Name',team='BUF',position='Running Back')
        other={**p,'player_id':'2','position':'Quarterback'}
        r=preview(pool,[p,other]); self.assertEqual([x['provider_id'] for x in r['suggestions']],['1'])
        self.assertEqual(r['unresolved'][0]['reason'],'Position mismatch')
        self.assertFalse(preview(pool,[p,{**p,'player_id':'3'}])['suggestions'])

    def test_priority(self):
        pool=[dict(id='a',name='Reserve',team='BUF',pos='RB',status='RES',reference_games=17),dict(id='b',name='Active',team='BUF',pos='RB',status='ACT',reference_games=8),dict(id='c',name='Other',team='BUF',pos='RB',status='ACT',reference_games=2)]
        r=preview(pool,[])
        self.assertEqual([p['id'] for p in r['uncovered_pool']],['b','c','a'])
        self.assertEqual(r['uncovered_active'],2)
        self.assertEqual(r['uncovered_eight_games'],2)

    def test_candidate_filter(self):
        from pool_identity import retrieve_preview
        pool=[dict(id='a',name='Same Name',team='BUF',pos='RB')]
        rows=[dict(player_id='1',player_name='Same Name',team='BUF',position='RB'),dict(player_id='2',player_name='Same Name',team='BUF',position='QB'),dict(player_id='3',player_name='Other',team='BUF',position='RB'),dict(player_id='4',player_name='Changed Name',team='BUF',position='RB')]
        class Client:
            def players(self,ids): return rows
        r=retrieve_preview(pool,['1'],{'4':'z'},Client())
        self.assertEqual(r['provider_records'],4)
        self.assertEqual(r['candidate_records'],3)
        self.assertEqual(r['outside_pool_candidates'],1)
        self.assertEqual(r['suggestions'],preview(pool,rows,{'4':'z'})['suggestions'])
        self.assertEqual({x['reason'] for x in r['unresolved']},{'Position mismatch','Existing mapping requires review'})
