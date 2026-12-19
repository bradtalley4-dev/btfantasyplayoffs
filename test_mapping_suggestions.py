import unittest
from provider_workflow import suggestions
class SuggestionsTest(unittest.TestCase):
 def test_review_only(self):
    rows=[dict(player_id='1',player_name='John Smith',team='BUF')]
    ref={('g','p'):dict(player_display_name='John Smith',team='BUF')}
    self.assertEqual(suggestions(rows,ref,{})[0]['reference_id'],'p')
    self.assertEqual(suggestions(rows,ref,{'2':'p'}),[])
    ref[('g','q')]=dict(player_display_name='John Smith',team='BUF')
    self.assertEqual(suggestions(rows,ref,{}),[])
 def test_team(self):
    self.assertEqual(suggestions([dict(player_id='1',player_name='John Smith',team='NYJ')],{('g','p'):dict(player_display_name='John Smith',team='BUF')},{}),[])
