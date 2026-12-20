import unittest
from season_identity import supplement
class SeasonIdentityTest(unittest.TestCase):
    def test_supplement(self):
        pool=[dict(id='a',name='Travis Etienne',team='JAX',pos='RB'),dict(id='b',name='Other',team='BUF',pos='QB')]
        row=dict(player_id='471',player_name='Travis Etienne Jr.',team='JAX',position='Running Back')
        report={'suggestions':[]}
        r=supplement(pool,report,[row,row]); self.assertEqual(r['suggestions'][0]['reference_id'],'a'); self.assertFalse(r['approved'])
        self.assertFalse(supplement(pool,report,[row,{**row,'team':'BUF'}])['suggestions'])
        self.assertFalse(supplement(pool,report,[row,{**row,'player_id':'472'}])['suggestions'])
        self.assertFalse(supplement(pool,report,[row],{'999':'a'})['suggestions'])
        self.assertFalse(supplement(pool,{'suggestions':[{'provider_id':'471','reference_id':'b'}]},[row])['suggestions'])

    def test_retrieval(self):
        from season_identity import retrieve_game_supplement
        class Client:
            def find_game(self, game): return '1256290'
            def game_stats(self, game):
                return [dict(game_id=game,player_id='471',player_name='Travis Etienne Jr.',team='JAX',position='Running Back')]
        pool=[dict(id='a',name='Travis Etienne',team='JAX',pos='RB')]
        game='2025_19_BUF_JAX'; report={'suggestions':[]}
        r=retrieve_game_supplement(pool,report,[game],client=Client())
        self.assertEqual(r['suggestions'][0]['reference_id'],'a')
        self.assertEqual(r['matched_games'],{game:'1256290'})
        self.assertFalse(r['approved'])
        with self.assertRaises(ValueError): retrieve_game_supplement(pool,report,[game,game],client=Client())
        class Wrong(Client):
            def game_stats(self,game): return [dict(game_id=game,team='DEN')]
        with self.assertRaises(ValueError): retrieve_game_supplement(pool,report,[game],client=Wrong())
