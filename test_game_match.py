import unittest
from bdl_adapter import Client
class GameMatch(unittest.TestCase):
 def test_match(self):
    c=Client('fake'); c.page=lambda p,e: {'data':[dict(id=7,season=2025,postseason=True,visitor_team={'abbreviation':'JAC'},home_team={'abbreviation':'BUF'})],'meta':{}}
    self.assertEqual(c.find_game('2025_19_JAX_BUF'),'7')
    with self.assertRaises(ValueError): c.find_game('2025_19_BUF_JAX')
 def test_ambiguous(self):
    c=Client('fake'); r=dict(id=7,season=2025,postseason=True,visitor_team={'abbreviation':'JAX'},home_team={'abbreviation':'BUF'}); c.page=lambda p,e: {'data':[r,r],'meta':{}}
    with self.assertRaises(ValueError): c.find_game('2025_19_JAX_BUF')
