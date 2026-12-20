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
