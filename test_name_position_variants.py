import unittest
from pool_identity import preview
from season_identity import supplement
from provider_workflow import suffix_key

class NamePositionVariants(unittest.TestCase):
    def test_suffix_variants(self):
        for name in ['James Cook, III ', 'James Cook,III', 'James Cook III. ', 'James Cook']:
            self.assertEqual(suffix_key(name), 'jamescook')
        self.assertNotEqual(suffix_key('John Jrue'), suffix_key('John'))
    def test_fullback(self):
        pool=[dict(id='a',name='Kyle Juszczyk',team='SF',pos='RB')]
        row=dict(player_id='1',player_name='Kyle Juszczyk',team='SF',position='Fullback')
        self.assertEqual(preview(pool,[row])['suggestions'][0]['reference_id'],'a')
        self.assertEqual(supplement(pool,{'suggestions':[]},[row])['suggestions'][0]['reference_id'],'a')
        self.assertFalse(preview(pool,[row,{**row,'player_id':'2','position':'RB'}])['suggestions'])
        self.assertFalse(preview(pool,[{**row,'team':'BUF'}])['suggestions'])
