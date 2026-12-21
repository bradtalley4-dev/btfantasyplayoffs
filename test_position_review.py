import unittest
from pool_identity import preview
from season_identity import supplement

class PositionReviewTest(unittest.TestCase):
    def setUp(self):
        self.pool=[dict(id='a',name='Edge Player',team='BUF',pos='DL')]
        self.row=dict(player_id='1',player_name='Edge Player',team='BUF',position='Linebacker')
    def test_flag_only(self):
        r=preview(self.pool,[self.row])
        self.assertFalse(r['suggestions'])
        self.assertEqual(r['position_review'][0]['position'],'DL')
        self.assertEqual(r['position_review'][0]['provider_position'],'LB')
        self.assertEqual(len(r['uncovered_pool']),1)
    def test_ambiguity_and_claims(self):
        for rows,pool,reviewed in [([self.row,{**self.row,'player_id':'2','position':'DL'}],self.pool,{}),([self.row],self.pool+[dict(id='b',name='Edge Player',team='BUF',pos='DB')],{}),([self.row],self.pool,{'2':'a'}),([dict(self.row,position='QB')],self.pool,{})]:
            self.assertFalse(preview(pool,rows,reviewed)['position_review'])
    def test_game_flag(self):
        r=supplement(self.pool,{'suggestions':[]},[self.row])
        self.assertFalse(r['suggestions'])
        self.assertEqual(len(r['position_review']),1)
